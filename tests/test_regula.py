import sys
from pathlib import Path

import pytest

from regula.acl import Message
from regula.acl import Performative as P
from regula.commitments import CommitmentStore, CState
from regula.organization import Organisation, OrganisationError
from regula.protocols import Conversation, ProtocolError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scenarios"))
import microgrid


# --- protocol ---------------------------------------------------------------
def test_contract_net_rejects_out_of_order_speech_act():
    conv = Conversation("c1")
    conv.apply(Message(P.CFP, "i", "p", "c1", {"kw": 10}))
    with pytest.raises(ProtocolError):
        conv.apply(Message(P.INFORM_DONE, "p", "i", "c1"))  # nothing was awarded


def test_conversation_must_start_with_cfp():
    with pytest.raises(ProtocolError):
        Conversation("c1").apply(Message(P.PROPOSE, "p", "i", "c1"))


# --- commitments --------------------------------------------------------------
def test_commitment_lifecycle_and_deadline_violation():
    store = CommitmentStore()
    store.apply_speech_act(Message(P.PROPOSE, "p", "i", "c1", {"kw": 5, "within": 1}), now=0)
    c = store.find("c1", "p")
    assert c.state is CState.CONDITIONAL
    store.apply_speech_act(Message(P.ACCEPT_PROPOSAL, "i", "p", "c1"), now=1)
    assert c.state is CState.DETACHED and c.deadline == 2
    assert store.tick(2) == []
    events = store.tick(3)
    assert c.state is CState.VIOLATED and events[0].kind == "violated"


def test_debtor_cancelling_detached_commitment_is_a_violation():
    store = CommitmentStore()
    store.apply_speech_act(Message(P.PROPOSE, "p", "i", "c1", {"kw": 5}), now=0)
    store.apply_speech_act(Message(P.ACCEPT_PROPOSAL, "i", "p", "c1"), now=0)
    events = store.apply_speech_act(Message(P.CANCEL, "p", "i", "c1"), now=1)
    assert [e.kind for e in events] == ["cancelled"]


# --- organisation ---------------------------------------------------------------
def test_role_cardinality_and_compatibility():
    org = Organisation.from_yaml(microgrid.SPEC)
    org.register("a", {"coordinator", "producer"})
    org.register("b", {"coordinator"})
    org.adopt("a", "coordinator")
    with pytest.raises(OrganisationError):       # max 1 coordinator
        org.adopt("b", "coordinator")
    with pytest.raises(OrganisationError):       # coordinator + producer not compatible
        org.adopt("a", "producer")


# --- whole scenario -------------------------------------------------------------
def test_scenario_blocks_sanctions_and_reorganises():
    monitor, agents = microgrid.run(steps=10)
    kinds = [(e.kind, e.agent) for e in monitor.log]
    assert ("blocked", "pv_parking") in kinds             # side-deal cfp regimented
    assert ("sanction", "pv_parking") in kinds            # second violation: missed deadline
    assert ("reorganise", "pv_backup") in kinds           # takes the producer role
    assert "producer" in monitor.org.roles_of("pv_backup")
    assert not monitor.org.roles_of("pv_parking")
    assert monitor.org.missing_roles() == {}
    assert agents[0].policy.covered_kw >= 50              # shortfall covered in the end
