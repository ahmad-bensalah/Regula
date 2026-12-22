import pytest

from regula.acl import Message
from regula.acl import Performative as P
from regula.agents import Agent, Coordinator, Supplier
from regula.commitments import CState
from regula.monitor import Monitor
from regula.organization import Organisation
from regula.protocols import Conversation, ProtocolError

SPEC = {
    "structural": {"group": {"name": "g", "roles": {"coordinator": {"min": 1, "max": 1},
                                                    "producer": {"min": 0, "max": 5}}}},
    "functional": {"goals": {"call": {"achieved_by": "cfp"}}, "missions": {"m": ["call"]}},
    "normative": [],
    "protocols": {"contract-net": {"initiator": ["coordinator"], "participant": ["producer"]}},
}


def test_initiator_may_ask_for_a_revised_offer_but_not_after_the_award():
    conv = Conversation("c")
    conv.apply(Message(P.CFP, "i", "p", "c", {"kw": 1}))
    conv.apply(Message(P.PROPOSE, "p", "i", "c", {"kw": 1, "price": 9}))
    conv.apply(Message(P.CFP, "i", "p", "c", {"kw": 1, "max_price": 5}))      # revision
    conv.apply(Message(P.PROPOSE, "p", "i", "c", {"kw": 1, "price": 5}))
    conv.apply(Message(P.ACCEPT_PROPOSAL, "i", "p", "c"))
    with pytest.raises(ProtocolError):
        conv.apply(Message(P.CFP, "i", "p", "c", {"kw": 1}))


def run_market(coordinator: Coordinator, suppliers: dict[str, Supplier], steps: int = 8,
               reputation: dict[str, float] | None = None):
    org = Organisation(SPEC)
    agents = [Agent("buyer", {"coordinator"}, coordinator)]
    agents += [Agent(n, {"producer"}, s) for n, s in suppliers.items()]
    for a in agents:
        org.register(a.name, a.capabilities)
        org.adopt(a.name, next(iter(a.capabilities)))
    monitor = Monitor(org)
    monitor.reputation.update(reputation or {})
    for t in range(steps):
        for a in agents:
            a.step(monitor, t)
        monitor.tick(t)
    return monitor


def test_expensive_offers_are_revised_down_to_the_floor_or_refused():
    buyer = Coordinator(need_kw=40, max_price=0.12)
    monitor = run_market(buyer, {
        "flexible": Supplier(capacity_kw=40, price=0.15, floor_price=0.11),
        "firm": Supplier(capacity_kw=40, price=0.16),
    })
    assert buyer.covered_kw == 40
    c = monitor.commitments.find("round-1", "flexible")
    assert c.consequent["price"] == 0.12 and c.state is CState.DISCHARGED
    assert monitor.violations == {}                       # every message was legal
    log = [str(e) for e in monitor.log]
    assert any("firm -> buyer: refuse" in line for line in log)


def test_without_a_price_cap_nothing_changes():
    buyer = Coordinator(need_kw=40)
    monitor = run_market(buyer, {"firm": Supplier(capacity_kw=40, price=0.16)})
    assert buyer.covered_kw == 40 and buyer.iteration == 0
    assert monitor.commitments.find("round-1", "firm").consequent["price"] == 0.16
