"""An LLM as the decision policy of an agent, under the monitor's control.

The LLM does not get a free text channel to other agents. It is shown its
roles, its open commitments, its inbox and the list of speech acts the
monitor would accept right now, and it must pick from that list. Its
answer is still submitted to the monitor, so a wrong or manipulated
answer is blocked and counted, like any other agent's.

The model is passed in as a plain function ``complete(prompt) -> str``, so
any provider (or a local model) can be used.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

from .acl import Message

PROMPT = """You are agent "{me}" in organisation "{group}".
Your roles: {roles}
Your open commitments: {commitments}
Messages received this step:
{inbox}

You may only perform one of these speech acts (index: performative -> receiver, conversation):
{moves}

Answer with JSON only: {{"choice": <index or null>, "content": {{...}}}}
Use null if the best action is to say nothing this step."""


@dataclass
class LLMPolicy:
    complete: Callable[[str], str]

    def decide(self, me, inbox, monitor, now):
        moves = monitor.legal_moves(me, new_conversation_id=f"{me}-{now}")
        if not moves:
            return []
        commitments = [str(c) for c in monitor.commitments if c.debtor == me]
        prompt = PROMPT.format(
            me=me, group=monitor.org.group, roles=sorted(monitor.org.roles_of(me)),
            commitments=commitments or "none",
            inbox="\n".join(f"- {m}" for m in inbox) or "- (none)",
            moves="\n".join(f"{i}: {m.performative.value} -> {m.receiver}, {m.conversation_id}"
                            for i, m in enumerate(moves)))
        try:
            answer = json.loads(self.complete(prompt))
            choice = answer.get("choice")
            if choice is None:
                return []
            move = moves[int(choice)]
            content = answer.get("content") or {}
        except (ValueError, TypeError, IndexError, AttributeError):
            return []  # unparseable answer: the agent stays silent this step
        return [Message(move.performative, me, move.receiver, move.conversation_id, content)]
