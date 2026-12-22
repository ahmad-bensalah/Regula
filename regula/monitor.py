"""The regulator: every message between agents goes through it.

Two classic ways to make agents follow rules are combined here:

* regimentation: a message that breaks the organisation (sender plays no
  allowed role) or the protocol (wrong speech act for the current state)
  is blocked and never reaches its receiver;
* enforcement: what cannot be prevented in advance (a promise that is not
  kept by its deadline, a mission that is not done in time) is detected
  afterwards and sanctioned.

Sanctions are graded. A first violation brings a warning; at the
suspension threshold the agent is suspended and leaves its roles, and the
monitor reorganises the group by giving those roles to other capable
agents. Each agent also has a public reputation, from 0 to 1, which
falls with each violation and rises with each kept commitment. This is the part that goes past input/output
guardrails: the control is on interactions and on the organisation.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .acl import MONITOR, Message
from .acl import Performative as P
from .commitments import CommitmentEvent, CommitmentStore
from .organization import Organisation
from .protocols import LegalMove, ProtocolError, ProtocolRegistry


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Event:
    t: int
    kind: str
    agent: str
    detail: str

    def __str__(self) -> str:
        return f"t={self.t:<2} {self.kind:<14} {self.agent:<11} {self.detail}"


class Monitor:
    def __init__(self, org: Organisation, sanction_threshold: int | None = None):
        self.org = org
        self.protocols = ProtocolRegistry()
        self.commitments = CommitmentStore()
        rules = org.sanctions
        self.warn_at: int = rules.get("warn_at", 1)
        self.threshold: int = sanction_threshold or rules.get("suspend_at", 2)
        self.penalty: float = rules.get("reputation_penalty", 0.3)
        self.reward: float = rules.get("reputation_reward", 0.05)
        self.reputation: defaultdict[str, float] = defaultdict(lambda: 1.0)
        self.inboxes: dict[str, list[Message]] = defaultdict(list)
        self.violations: Counter[str] = Counter()
        self.achieved: set[tuple[str, str]] = set()   # (role, goal)
        self._reported_norms: set[tuple] = set()
        self.log: list[Event] = []

    # --- message path -----------------------------------------------------
    def submit(self, msg: Message, now: int) -> Verdict:
        reasons = self._check(msg)
        if reasons:
            self._record(now, "blocked", msg.sender, f"{msg.performative.value} -> "
                         f"{msg.receiver}: {'; '.join(reasons)}")
            self._violation(msg.sender, now, "regimentation: " + reasons[0])
            return Verdict(False, tuple(reasons))

        self.protocols.apply(msg)
        events = self.commitments.apply_speech_act(msg, now)
        self._mark_goals(msg)
        self.inboxes[msg.receiver].append(msg)
        self._record(now, "delivered", msg.sender, str(msg))
        if msg.performative is P.INFORM_DONE:   # a commitment was kept
            self.reputation[msg.sender] = min(1.0, self.reputation[msg.sender] + self.reward)
        for e in events:
            self._on_commitment_event(e, now)
        return Verdict(True)

    def _check(self, msg: Message) -> list[str]:
        reasons = []
        if not self.org.roles_of(msg.sender):
            reasons.append(f"{msg.sender} plays no role in {self.org.group}")
        else:
            opening = self.protocols.is_opening(msg)
            conv = self.protocols.conversations.get(msg.conversation_id)
            is_initiator = opening or (conv is not None and conv.initiator == msg.sender)
            position = "initiator" if is_initiator else "participant"
            if not self.org.may_play(msg.sender, msg.protocol, position):
                reasons.append(f"no role of {msg.sender} may be {position} in {msg.protocol}")
            if opening and not self.org.may_play(msg.receiver, msg.protocol, "participant"):
                reasons.append(f"{msg.receiver} may not be participant in {msg.protocol}")
        try:
            self.protocols.check(msg)
        except ProtocolError as e:
            reasons.append(str(e))
        try:
            self.commitments.check(msg)
        except ValueError as e:
            reasons.append(str(e))
        return reasons

    def legal_moves(self, agent: str, new_conversation_id: str) -> list[LegalMove]:
        """What the agent may say now. Used to constrain an LLM policy."""
        moves = list(self.protocols.legal_moves(agent))
        if self.org.may_play(agent, "contract-net", "initiator"):
            for p in sorted({a for a in self.org.assignment
                             if self.org.may_play(a, "contract-net", "participant")}):
                moves.append(LegalMove(P.CFP, p, new_conversation_id))
        return [m for m in moves
                if not self._check(Message(m.performative, agent, m.receiver, m.conversation_id))]

    # --- enforcement ----------------------------------------------------
    def tick(self, now: int) -> None:
        for e in self.commitments.tick(now):
            self._on_commitment_event(e, now)
        for norm in self.org.obligations():
            if norm.deadline is None or now <= norm.deadline:
                continue
            goals = self.org.missions[norm.mission]
            if all((norm.role, g) in self.achieved for g in goals):
                continue
            for agent in self.org.holders(norm.role):
                key = (norm, agent)
                if key not in self._reported_norms:
                    self._reported_norms.add(key)
                    self._violation(agent, now, f"obligation {norm.mission} not done by t={norm.deadline}")

    def _mark_goals(self, msg: Message) -> None:
        for goal, trigger in self.org.goal_trigger.items():
            if msg.performative.value == trigger:
                for role in self.org.roles_of(msg.sender):
                    self.achieved.add((role, goal))

    def _on_commitment_event(self, e: CommitmentEvent, now: int) -> None:
        c = e.commitment
        self._violation(c.debtor, now, f"commitment {e.kind}: {c}")
        self._notify(c.creditor, c.conversation_id, now,
                     {"event": f"commitment-{e.kind}", "debtor": c.debtor, "offer": c.consequent})

    def _violation(self, agent: str, now: int, why: str) -> None:
        self.violations[agent] += 1
        n = self.violations[agent]
        self.reputation[agent] = max(0.0, self.reputation[agent] - self.penalty)
        self._record(now, "violation", agent, f"#{n} {why}")
        if agent in self.org.suspended:
            return
        if n >= self.threshold:
            self._sanction(agent, now)
        elif n >= self.warn_at:
            self._record(now, "warning", agent, f"reputation {self.reputation[agent]:.2f}, "
                         f"suspension at {self.threshold} violations")
            self._notify(agent, "org", now, {"event": "warning", "violations": n,
                                             "reputation": self.reputation[agent]})

    def _sanction(self, agent: str, now: int) -> None:
        roles = self.org.roles_of(agent)
        self.org.suspended.add(agent)
        for r in roles:
            self.org.leave(agent, r)
        self._record(now, "sanction", agent, f"suspended, leaves {sorted(roles)}")
        for r in sorted(roles):
            new = self.org.find_replacement(r)
            if new:
                self.org.adopt(new, r)
                self._record(now, "reorganise", new, f"adopts {r} (was {agent})")
            for a in self.org.assignment:
                if self.org.roles_of(a):
                    self._notify(a, "org", now, {"event": "reorganisation", "role": r,
                                                 "left": agent, "adopted_by": new})
        missing = self.org.missing_roles()
        if missing:
            self._record(now, "ill-formed", self.org.group, f"missing roles {missing}")

    # --- helpers --------------------------------------------------------------
    def _notify(self, to: str, conv: str, now: int, content: dict) -> None:
        self.inboxes[to].append(Message(P.INFORM, MONITOR, to, conv, content, protocol="institution"))

    def _record(self, t: int, kind: str, agent: str, detail: str) -> None:
        self.log.append(Event(t, kind, agent, detail))
