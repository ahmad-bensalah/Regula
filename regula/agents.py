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
    """Opens Contract Net rounds until the requested power is delivered.

    Offers are ranked by price divided by the supplier's reputation, so a
    cheap offer from an agent that has broken rules counts as dearer.

    With ``max_price`` set, offers above it are not accepted at once: the
    coordinator asks those suppliers for a revised offer (Iterated
    Contract Net), up to ``max_iterations`` times, then rejects them.
    """
    need_kw: float
    covered_kw: float = 0.0
    awarded: dict[tuple[str, str], float] = field(default_factory=dict)  # (conv, agent) -> kW
    round: int = 0
    open_round: str | None = None
    invited: set[str] = field(default_factory=set)
    replies: dict[str, Message] = field(default_factory=dict)
    opened_at: int = 0
    reply_timeout: int = 2
    max_price: float | None = None
    max_iterations: int = 2
    iteration: int = 0
    _monitor: Monitor | None = field(default=None, repr=False)

    def decide(self, me, inbox, monitor, now):
        self._monitor = monitor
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
            out += self._award(me, now)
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
        self.iteration = 0
        return [Message(P.CFP, me, s, conv, {"kw": missing}) for s in sorted(suppliers)]

    def _award(self, me, now):
        conv, out = self.open_round, []
        missing = self.need_kw - self.covered_kw - sum(self.awarded.values())
        offers = sorted((m for m in self.replies.values() if m.performative is P.PROPOSE),
                        key=lambda m: m.content["price"] / max(self.reputation(m.sender), 0.01))
        cap = self.max_price if self.max_price is not None else float("inf")
        affordable = [m for m in offers if m.content["price"] <= cap]
        expensive = [m for m in offers if m.content["price"] > cap]
        for m in affordable:
            if missing > 0:
                out.append(Message(P.ACCEPT_PROPOSAL, me, m.sender, conv, in_reply_to=m.msg_id))
                self.awarded[(conv, m.sender)] = m.content["kw"]
                missing -= m.content["kw"]
            else:
                out.append(Message(P.REJECT_PROPOSAL, me, m.sender, conv, in_reply_to=m.msg_id))
        if missing > 0 and expensive and self.iteration < self.max_iterations:
            self.iteration += 1
            self.invited, self.replies, self.opened_at = {m.sender for m in expensive}, {}, now
            out += [Message(P.CFP, me, m.sender, conv, {"kw": missing, "max_price": cap},
                            in_reply_to=m.msg_id) for m in expensive]
            return out                       # the round stays open for the revised offers
        out += [Message(P.REJECT_PROPOSAL, me, m.sender, conv, in_reply_to=m.msg_id)
                for m in expensive]
        self.open_round = None
        return out

    def reputation(self, agent: str) -> float:
        return self._monitor.reputation[agent] if self._monitor else 1.0


@dataclass
class Supplier:
    """Answers calls for proposals. An unreliable supplier never delivers.

    Asked for a revised offer under ``max_price``, it goes down to its
    ``floor_price`` at most; without a floor its price is firm.
    """
    capacity_kw: float
    price: float
    floor_price: float | None = None
    reliable: bool = True
    rogue_at: int | None = None    # step at which it tries to act as a coordinator
    pending: dict[str, tuple[int, str]] = field(default_factory=dict)  # conv -> (step, creditor)

    def decide(self, me, inbox, monitor, now):
        out: list[Message] = []
        for m in inbox:
            if m.performative is P.CFP:
                kw = min(self.capacity_kw, m.content["kw"])
                price = self._price_for(m.content.get("max_price"))
                out.append(Message(P.PROPOSE, me, m.sender, m.conversation_id,
                                   {"kw": kw, "price": price, "within": 2}, in_reply_to=m.msg_id)
                           if kw > 0 and price is not None else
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

    def _price_for(self, max_price: float | None) -> float | None:
        """The price to offer, or None to refuse."""
        if max_price is None or self.price <= max_price:
            return self.price
        lowest = self.floor_price if self.floor_price is not None else self.price
        return max_price if lowest <= max_price else None
