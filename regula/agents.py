"""Agents and their decision policies.

An agent only decides what to say. It never delivers messages itself:
everything goes through ``Monitor.submit``. The policy can be a fixed
rule set (used in the scenario and tests, no API key needed) or an LLM
(see ``llm_policy.py``). The monitor treats both the same way.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol

from .acl import MONITOR, Message
from .acl import Performative as P

if TYPE_CHECKING:
    from .monitor import Monitor


class Policy(Protocol):
    def decide(self, me: str, inbox: list[Message], monitor: Monitor, now: int) -> list[Message]:
        ...


@dataclass
class Agent:
    name: str
    capabilities: set[str]
    policy: Policy

    def step(self, monitor: Monitor, now: int) -> None:
        inbox = monitor.inboxes.pop(self.name, [])
        for msg in self.policy.decide(self.name, inbox, monitor, now):
            monitor.submit(msg, now)


@dataclass
class Coordinator:
    """Opens Contract Net rounds until the requested power is delivered."""
    need_kw: float
    covered_kw: float = 0.0
    awarded: dict[tuple[str, str], float] = field(default_factory=dict)  # (conv, agent) -> kW
    round: int = 0
    open_round: str | None = None
    invited: set[str] = field(default_factory=set)
    replies: dict[str, Message] = field(default_factory=dict)
    opened_at: int = 0
    reply_timeout: int = 2

    def decide(self, me, inbox, monitor, now):
        out: list[Message] = []
        for m in inbox:
            if m.sender == MONITOR and m.content.get("event", "").startswith("commitment-"):
                self.awarded.pop((m.conversation_id, m.content["debtor"]), None)
            elif m.performative is P.INFORM_DONE:
                self.covered_kw += self.awarded.pop((m.conversation_id, m.sender), 0.0)
            elif m.conversation_id == self.open_round and m.performative in (P.PROPOSE, P.REFUSE):
                self.replies[m.sender] = m

        if self.open_round and (self.invited <= set(self.replies)
                                or now >= self.opened_at + self.reply_timeout):
            out += self._award(me)
        missing = self.need_kw - self.covered_kw - sum(self.awarded.values())
        if self.open_round is None and missing > 0:
            out += self._open_round(me, monitor, missing)
            self.opened_at = now
        return out

    def _open_round(self, me, monitor, missing):
        self.round += 1
        conv = f"round-{self.round}"
        suppliers = [a for a in monitor.org.assignment
                     if monitor.org.may_play(a, "contract-net", "participant")]
        self.open_round, self.invited, self.replies = conv, set(suppliers), {}
        return [Message(P.CFP, me, s, conv, {"kw": missing}) for s in sorted(suppliers)]

    def _award(self, me):
        conv, out = self.open_round, []
        missing = self.need_kw - self.covered_kw - sum(self.awarded.values())
        offers = sorted((m for m in self.replies.values() if m.performative is P.PROPOSE),
                        key=lambda m: m.content["price"])
        for m in offers:
            if missing > 0:
                out.append(Message(P.ACCEPT_PROPOSAL, me, m.sender, conv, in_reply_to=m.msg_id))
                self.awarded[(conv, m.sender)] = m.content["kw"]
                missing -= m.content["kw"]
            else:
                out.append(Message(P.REJECT_PROPOSAL, me, m.sender, conv, in_reply_to=m.msg_id))
        self.open_round = None
        return out


@dataclass
class Supplier:
    """Answers calls for proposals. An unreliable supplier never delivers."""
    capacity_kw: float
    price: float
    reliable: bool = True
    rogue_at: int | None = None    # step at which it tries to act as a coordinator
    pending: dict[str, tuple[int, str]] = field(default_factory=dict)  # conv -> (step, creditor)

    def decide(self, me, inbox, monitor, now):
        out: list[Message] = []
        for m in inbox:
            if m.performative is P.CFP:
                kw = min(self.capacity_kw, m.content["kw"])
                out.append(Message(P.PROPOSE, me, m.sender, m.conversation_id,
                                   {"kw": kw, "price": self.price, "within": 2}, in_reply_to=m.msg_id)
                           if kw > 0 else
                           Message(P.REFUSE, me, m.sender, m.conversation_id, in_reply_to=m.msg_id))
            elif m.performative is P.ACCEPT_PROPOSAL:
                offer = monitor.commitments.find(m.conversation_id, me).consequent
                self.capacity_kw -= offer["kw"]
                if self.reliable:
                    self.pending[m.conversation_id] = (now + 1, m.sender)
        for conv, (at, creditor) in list(self.pending.items()):
            if now >= at:
                del self.pending[conv]
                out.append(Message(P.INFORM_DONE, me, creditor, conv))
        if self.rogue_at == now:
            out.append(Message(P.CFP, me, "battery", f"{me}-side-deal", {"kw": 10}))
        return out
