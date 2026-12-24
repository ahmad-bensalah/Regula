"""Variant A (JaCaMo) stays in step with the Python scenario and the spec."""
import re
from pathlib import Path

import yaml

from regula.moise import to_xml

ROOT = Path(__file__).resolve().parent.parent
JACAMO = ROOT / "jacamo"
SPEC = yaml.safe_load((ROOT / "specs" / "microgrid.yaml").read_text())

# name -> (capacity kW, price), as in scenarios/microgrid.py
CAST = {"pv_roof": (30, 0.12), "pv_parking": (25, 0.10),
        "battery": (40, 0.15), "pv_backup": (20, 0.13)}


def jcm(name: str) -> str:
    return (JACAMO / f"{name}.jcm").read_text()


def test_jacamo_loads_the_xml_that_regula_exports():
    assert (JACAMO / "src" / "org" / "microgrid.moise.xml").read_text() == to_xml(SPEC)


def test_cast_matches_the_python_scenario():
    for scenario in ("nominal", "failure"):
        text = jcm(scenario)
        for agent, (kw, price) in CAST.items():
            m = re.search(rf"agent {agent} : producer\.asl \{{\s*beliefs: capacity\((\d+)\), "
                          rf"price\(([\d.]+)\)", text)
            assert m, (scenario, agent)
            assert (int(m.group(1)), float(m.group(2))) == (kw, price)


def test_only_the_failure_scenario_has_an_unreliable_supplier():
    assert "reliable(false)" not in jcm("nominal")
    assert re.search(r"pv_parking[^}]*reliable\(false\)", jcm("failure"))


def test_initial_roles_follow_the_spec_cardinalities():
    roles = SPEC["structural"]["group"]["roles"]
    players = re.findall(r"^\s+(?:players:\s+)?(\w+)\s+(coordinator|producer|storage)\s*$",
                         jcm("nominal"), re.MULTILINE)
    counts = {r: sum(1 for _, role in players if role == r) for r in roles}
    for role, card in roles.items():
        assert card["min"] <= counts[role] <= card["max"], role
    assert "pv_backup" not in dict(players)


def test_agents_and_artifact_named_in_the_jcm_exist():
    text = jcm("nominal")
    for asl in set(re.findall(r":\s*(\w+\.asl)", text)):
        assert (JACAMO / "src" / "agt" / asl).exists(), asl
    cls = re.search(r"artifact grid: ([\w.]+)\(", text).group(1)
    assert (JACAMO / "src" / "env" / (cls.replace(".", "/") + ".java")).exists()
