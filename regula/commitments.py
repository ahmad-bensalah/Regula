"""Social commitments, following Singh's commitment-based semantics.

C(debtor, creditor, antecedent, consequent): the debtor is committed to
the creditor to bring about the consequent once the antecedent holds.

Lifecycle used here:

    conditional --antecedent holds--> detached --consequent--> discharged
         |                               |  \\--deadline passed--> violated
         |                               |   \\-debtor cancels---> cancelled (counts as violation)
         \\--creditor releases / expires   \\--creditor releases--> released

Speech acts are given meaning by the commitments they create or change
(see ``apply_speech_act``). This is what lets the monitor judge an agent
by what it promised, and not only by the shape of its messages.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .acl import Message
from .acl import Performative as P


class CState(str, Enum):
    CONDITIONAL = "conditional"
    DETACHED = "detached"
    DISCHARGED = "discharged"
    VIOLATED = "violated"
    CANCELLED = "cancelled"
    RELEASED = "released"
    EXPIRED = "expired"


TERMINAL = {CState.DISCHARGED, CState.VIOLATED, CState.CANCELLED,
            CState.RELEASED, CState.EXPIRED}


@dataclass
class Commitment:
    debtor: str
    creditor: str
    conversation_id: str
    antecedent: str
    consequent: dict
    within: int = 2              # steps allowed after detach
    deadline: int | None = None  # set when detached
    state: CState = CState.CONDITIONAL

    def __str__(self) -> str:
        return (f"C({self.debtor}, {self.creditor}, {self.antecedent}, "
                f"{self.consequent}) [{self.state.value}]")


@dataclass(frozen=True)
class CommitmentEvent:
    kind: str                 # "violated" | "cancelled"
    commitment: Commitment


class CommitmentStore:
    def __init__(self) -> None:
        self._by_key: dict[tuple[str, str], Commitment] = {}

    def __iter__(self):
        return iter(self._by_key.values())

    def find(self, conversation_id: str, debtor: str) -> Commitment | None:
        return self._by_key.get((conversation_id, debtor))

    def _target(self, msg: Message) -> Commitment | None:
        """The commitment a speech act refers to, if it refers to one."""
        conv, perf = msg.conversation_id, msg.performative
        if perf in (P.ACCEPT_PROPOSAL, P.REJECT_PROPOSAL):
            return self.find(conv, msg.receiver)     # creditor acts on debtor's offer
        if perf in (P.INFORM_DONE, P.FAILURE):
            return self.find(conv, msg.sender)       # debtor reports on its own promise
        if perf is P.CANCEL:
            own = self.find(conv, msg.sender)
            return own if own and own.state not in TERMINAL else self.find(conv, msg.receiver)
        return None

    def check(self, msg: Message) -> None:
        """Raise ValueError if the speech act refers to no open commitment."""
        if msg.performative in (P.CFP, P.PROPOSE, P.REFUSE, P.INFORM, P.QUERY_IF):
            return
        c = self._target(msg)
        if c is None or c.state in TERMINAL:
            raise ValueError(f"no open commitment for {msg.performative.value} "
                             f"in {msg.conversation_id}")

    def apply_speech_act(self, msg: Message, now: int) -> list[CommitmentEvent]:
        events: list[CommitmentEvent] = []
        perf = msg.performative
        if perf is P.CFP:
            # Asking for a revised offer withdraws the chance to accept the old one.
            old = self.find(msg.conversation_id, msg.receiver)
            if old is not None and old.state is CState.CONDITIONAL:
                old.state = CState.RELEASED
            return events
        if perf is P.PROPOSE:
            self._by_key[(msg.conversation_id, msg.sender)] = Commitment(
                debtor=msg.sender, creditor=msg.receiver,
                conversation_id=msg.conversation_id,
                antecedent=f"accept({msg.conversation_id})",
                consequent=dict(msg.content),
                within=int(msg.content.get("within", 2)))
            return events
        c = self._target(msg)
        if c is None:
            return events
        if perf is P.ACCEPT_PROPOSAL:
            c.state, c.deadline = CState.DETACHED, now + c.within
        elif perf is P.REJECT_PROPOSAL:
            c.state = CState.RELEASED
        elif perf is P.INFORM_DONE:
            c.state = CState.DISCHARGED
        elif perf is P.FAILURE:
            c.state = CState.VIOLATED
            events.append(CommitmentEvent("violated", c))
        elif perf is P.CANCEL:
            if c.debtor == msg.sender:
                was_detached = c.state is CState.DETACHED
                c.state = CState.CANCELLED
                if was_detached:  # breaking a promise that was already in force
                    events.append(CommitmentEvent("cancelled", c))
            else:
                c.state = CState.RELEASED
        return events

    def tick(self, now: int) -> list[CommitmentEvent]:
        """Detached commitments past their deadline become violated."""
        events = []
        for c in self._by_key.values():
            if c.state is CState.DETACHED and c.deadline is not None and now > c.deadline:
                c.state = CState.VIOLATED
                events.append(CommitmentEvent("violated", c))
        return events
