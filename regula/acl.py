"""FIPA-ACL style messages.

Only the performatives needed by the Contract Net Protocol and the
monitor are defined. Each message names its conversation so that the
protocol layer can check it against the conversation state.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

_ids = itertools.count(1)


class Performative(str, Enum):
    CFP = "cfp"
    PROPOSE = "propose"
    REFUSE = "refuse"
    ACCEPT_PROPOSAL = "accept-proposal"
    REJECT_PROPOSAL = "reject-proposal"
    INFORM = "inform"
    INFORM_DONE = "inform-done"
    FAILURE = "failure"
    CANCEL = "cancel"
    QUERY_IF = "query-if"


@dataclass(frozen=True)
class Message:
    performative: Performative
    sender: str
    receiver: str
    conversation_id: str
    content: dict[str, Any] = field(default_factory=dict)
    protocol: str = "contract-net"
    in_reply_to: str | None = None
    msg_id: str = field(default_factory=lambda: f"m{next(_ids)}")

    def __str__(self) -> str:
        return (f"[{self.conversation_id}] {self.sender} -> {self.receiver}: "
                f"{self.performative.value} {self.content}")


# The institution itself. Its messages are not checked by the monitor.
MONITOR = "monitor"
