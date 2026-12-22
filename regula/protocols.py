"""Interaction protocols as explicit state machines.

The Contract Net Protocol (FIPA SC00029), with the iteration of the
Iterated Contract Net (FIPA SC00030), is tracked per pair
(initiator, participant) inside one conversation. A speech act that has
no transition from the current state is a protocol error: the monitor
blocks it before it reaches the receiver.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .acl import Message
from .acl import Performative as P

I2P, P2I = "initiator->participant", "participant->initiator"

# (state, performative, direction) -> next state
CONTRACT_NET: dict[tuple[str, P, str], str] = {
    ("start", P.CFP, I2P): "cfp-sent",
    ("cfp-sent", P.PROPOSE, P2I): "proposed",
    ("cfp-sent", P.REFUSE, P2I): "closed",
    ("proposed", P.ACCEPT_PROPOSAL, I2P): "awarded",
    ("proposed", P.REJECT_PROPOSAL, I2P): "closed",
    # Iterated Contract Net (FIPA SC00030): the initiator asks for a revised offer.
    ("proposed", P.CFP, I2P): "cfp-sent",
    ("awarded", P.INFORM_DONE, P2I): "closed",
    ("awarded", P.FAILURE, P2I): "closed",
    ("awarded", P.CANCEL, I2P): "closed",
    ("awarded", P.CANCEL, P2I): "closed",
}


class ProtocolError(Exception):
    pass


@dataclass(frozen=True)
class LegalMove:
    performative: P
    receiver: str
    conversation_id: str


@dataclass
class Conversation:
    id: str
    initiator: str | None = None
    states: dict[str, str] = field(default_factory=dict)  # participant -> state

    def _locate(self, msg: Message) -> tuple[str, str]:
        """Return (participant, direction) for a message."""
        if self.initiator is None or msg.sender == self.initiator:
            return msg.receiver, I2P
        if msg.receiver == self.initiator:
            return msg.sender, P2I
        raise ProtocolError(f"{msg.sender} is not part of conversation {self.id}")

    def next_state(self, msg: Message) -> tuple[str, str]:
        if self.initiator is None and msg.performative is not P.CFP:
            raise ProtocolError(f"conversation {self.id} must start with a cfp")
        participant, direction = self._locate(msg)
        state = self.states.get(participant, "start")
        nxt = CONTRACT_NET.get((state, msg.performative, direction))
        if nxt is None:
            raise ProtocolError(
                f"'{msg.performative.value}' is not allowed in state '{state}' "
                f"of {self.id} ({direction})")
        return participant, nxt

    def apply(self, msg: Message) -> None:
        participant, nxt = self.next_state(msg)
        if self.initiator is None:
            self.initiator = msg.sender
        self.states[participant] = nxt

    def legal_moves(self, agent: str) -> list[LegalMove]:
        moves = []
        for participant, state in self.states.items():
            if agent == self.initiator:
                direction, receiver = I2P, participant
            elif agent == participant:
                direction, receiver = P2I, self.initiator
            else:
                continue
            for (s, perf, d) in CONTRACT_NET:
                if s == state and d == direction:
                    moves.append(LegalMove(perf, receiver, self.id))
        return moves


class ProtocolRegistry:
    def __init__(self) -> None:
        self.conversations: dict[str, Conversation] = {}

    def get(self, conversation_id: str) -> Conversation:
        return self.conversations.setdefault(conversation_id, Conversation(conversation_id))

    def is_opening(self, msg: Message) -> bool:
        conv = self.conversations.get(msg.conversation_id)
        return conv is None or conv.initiator is None

    def check(self, msg: Message) -> None:
        conv = self.conversations.get(msg.conversation_id) or Conversation(msg.conversation_id)
        conv.next_state(msg)  # dry run: does not create or change anything

    def apply(self, msg: Message) -> None:
        self.get(msg.conversation_id).apply(msg)

    def legal_moves(self, agent: str) -> list[LegalMove]:
        return [m for c in self.conversations.values() for m in c.legal_moves(agent)]
