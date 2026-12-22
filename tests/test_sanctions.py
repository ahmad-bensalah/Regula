import sys
from pathlib import Path

from regula.agents import Coordinator, Supplier
from regula.commitments import CState

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scenarios"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import microgrid
from test_iterated_cnp import run_market


def test_warning_comes_before_suspension():
    monitor, _ = microgrid.run(steps=10)
    kinds = [e.kind for e in monitor.log if e.agent == "pv_parking"]
    assert kinds.index("warning") < kinds.index("sanction")


def test_reputation_falls_with_violations_and_rises_with_kept_promises():
    monitor, _ = microgrid.run(steps=10)
    assert round(monitor.reputation["pv_parking"], 2) == 0.4     # two violations
    assert monitor.reputation["pv_roof"] == 1.0                  # kept, capped at 1
    low = run_market(Coordinator(need_kw=10), {"s": Supplier(capacity_kw=10, price=0.1)},
                     reputation={"s": 0.5})
    assert low.reputation["s"] == 0.55                           # one kept commitment


def test_a_cheap_offer_from_a_low_reputation_supplier_counts_as_dearer():
    buyer = Coordinator(need_kw=30)
    monitor = run_market(buyer, {"cheap": Supplier(capacity_kw=30, price=0.10),
                                 "trusted": Supplier(capacity_kw=30, price=0.12)},
                         reputation={"cheap": 0.5})              # 0.10 / 0.5 = 0.20 > 0.12
    assert buyer.covered_kw == 30
    assert monitor.commitments.find("round-1", "trusted").state is CState.DISCHARGED
    assert monitor.commitments.find("round-1", "cheap").state is CState.RELEASED
