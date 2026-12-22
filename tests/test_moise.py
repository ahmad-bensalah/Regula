import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

from regula.moise import to_xml

ROOT = Path(__file__).resolve().parent.parent
SPEC = yaml.safe_load((ROOT / "specs" / "microgrid.yaml").read_text())
NS = {"os": "http://moise.sourceforge.net/os"}


def parse() -> ET.Element:
    return ET.fromstring(to_xml(SPEC))


def test_structure_roles_cardinality_and_compatibility():
    root = parse()
    roles = {r.get("id"): (r.get("min"), r.get("max"))
             for r in root.findall(".//os:group-specification/os:roles/os:role", NS)}
    assert roles == {"coordinator": ("1", "1"), "producer": ("2", "4"), "storage": ("0", "2")}
    [c] = root.findall(".//os:formation-constraints/os:compatibility", NS)
    assert (c.get("from"), c.get("to"), c.get("bi-dir")) == ("producer", "storage", "true")


def test_functional_scheme_missions_and_norms():
    root = parse()
    plan = root.find(".//os:scheme/os:goal/os:plan", NS)
    assert plan.get("operator") == "sequence"
    assert [g.get("id") for g in plan] == ["call_for_flexibility", "award_contracts",
                                           "deliver_energy"]
    missions = {m.get("id") for m in root.findall(".//os:scheme/os:mission", NS)}
    assert missions == {"m_dispatch", "m_supply"}
    norms = [(n.get("type"), n.get("role"), n.get("mission"))
             for n in root.findall(".//os:norm", NS)]
    assert ("obligation", "coordinator", "m_dispatch") in norms
    assert ("permission", "storage", "m_supply") in norms


def test_committed_file_is_up_to_date():
    assert (ROOT / "specs" / "microgrid.moise.xml").read_text() == to_xml(SPEC)
