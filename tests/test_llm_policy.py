import json
import sys
from pathlib import Path

from regula.acl import Performative as P
from regula.llm_policy import LLMPolicy

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scenarios"))
import microgrid


def test_llm_policy_can_only_pick_legal_moves():
    monitor, _ = microgrid.build()
    seen = {}

    def fake_llm(prompt: str) -> str:
        seen["prompt"] = prompt
        return json.dumps({"choice": 0, "content": {"kw": 50}})

    msgs = LLMPolicy(fake_llm).decide("grid_ctrl", [], monitor, now=0)
    assert "cfp -> " in seen["prompt"]
    assert msgs and msgs[0].performative is P.CFP
    assert monitor.submit(msgs[0], now=0).allowed

    # A producer has no legal move before any cfp, so the model is not even asked.
    assert LLMPolicy(lambda p: "{}").decide("pv_roof", [], monitor, now=0) == []


def test_llm_policy_garbage_answer_means_silence():
    monitor, _ = microgrid.build()
    assert LLMPolicy(lambda p: "I will email the battery directly").decide(
        "grid_ctrl", [], monitor, now=0) == []
