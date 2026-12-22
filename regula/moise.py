"""Export an organisation spec to Moise's XML format.

The file this writes can be loaded by Moise in JaCaMo
(``organisation o : microgrid.moise.xml``), so the same organisation can
be run on a reference platform and compared with Regula's monitor.

What maps directly:
  roles, group cardinalities, compatibilities  -> structural specification
  goals and missions                            -> functional specification (one scheme)
  obligations and permissions                   -> normative specification

What does not:
  * Regula's goals are flat. Moise needs one root goal with a plan, so
    the goals become a ``sequence`` in the order of the missions.
  * Norm deadlines are kept as an XML comment; Moise expresses time in
    other ways.
  * The ``protocols`` section has no Moise counterpart and is left out.

Usage:  python -m regula.moise specs/microgrid.yaml -o specs/microgrid.moise.xml
"""
from __future__ import annotations

import argparse
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

NS = "http://moise.sourceforge.net/os"
XSI = "http://www.w3.org/2001/XMLSchema-instance"


def to_moise(spec: dict) -> ET.Element:
    s, f, n = spec["structural"], spec["functional"], spec["normative"]
    group = s["group"]["name"]
    root = ET.Element("organisational-specification", {
        "id": group, "os-version": "0.8", "xmlns": NS, "xmlns:xsi": XSI,
        "xsi:schemaLocation": f"{NS} http://moise.sourceforge.net/xml/os.xsd"})

    # structural
    ss = ET.SubElement(root, "structural-specification")
    defs = ET.SubElement(ss, "role-definitions")
    for role in s["group"]["roles"]:
        ET.SubElement(defs, "role", {"id": role})
    gs = ET.SubElement(ss, "group-specification", {"id": group})
    roles = ET.SubElement(gs, "roles")
    for role, card in s["group"]["roles"].items():
        ET.SubElement(roles, "role", {"id": role, "min": str(card.get("min", 0)),
                                      "max": str(card.get("max", 99))})
    if s.get("compatibility"):
        fc = ET.SubElement(gs, "formation-constraints")
        for a, b in s["compatibility"]:
            ET.SubElement(fc, "compatibility", {"from": a, "to": b, "type": "compatibility",
                                                "scope": "intra-group", "bi-dir": "true"})

    # functional
    fs = ET.SubElement(root, "functional-specification")
    scheme_id = f.get("scheme", f"{group}_scheme")
    scheme = ET.SubElement(fs, "scheme", {"id": scheme_id})
    top = ET.SubElement(scheme, "goal", {"id": scheme_id})
    plan = ET.SubElement(top, "plan", {"operator": "sequence"})
    ordered = [g for goals in f["missions"].values() for g in goals]
    for g in dict.fromkeys(ordered):
        ET.SubElement(plan, "goal", {"id": g})
    for mission, goals in f["missions"].items():
        m = ET.SubElement(scheme, "mission", {"id": mission, "min": "1"})
        for g in goals:
            ET.SubElement(m, "goal", {"id": g})

    # normative
    ns = ET.SubElement(root, "normative-specification")
    for i, norm in enumerate(n, 1):
        if norm.get("deadline") is not None:
            ns.append(ET.Comment(f" n{i}: Regula deadline t={norm['deadline']} "))
        ET.SubElement(ns, "norm", {"id": f"n{i}", "type": norm["type"],
                                   "role": norm["role"], "mission": norm["mission"]})
    return root


def to_xml(spec: dict) -> str:
    root = to_moise(spec)
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Export a Regula organisation to Moise XML")
    parser.add_argument("spec", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args(argv)
    xml = to_xml(yaml.safe_load(args.spec.read_text()))
    if args.output:
        args.output.write_text(xml)
    else:
        print(xml, end="")


if __name__ == "__main__":
    main()
