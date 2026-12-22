"""An explicit organisation, in the spirit of MOISE+ (and AGR for groups).

Three specifications are loaded from YAML:

* structural: roles, one group with role cardinalities, role compatibility
* functional: goals and the missions that group them
* normative: obligations / permissions from roles to missions

A fourth section, ``protocols``, says which roles may act as initiator or
participant of each interaction protocol. It is not part of MOISE+; it is
how this project links the organisation to the interaction layer.

The organisation is a runtime object: agents adopt and leave roles while
the system runs, which is what makes reorganisation possible.

Simplifications compared with MOISE+: one group, no sub-groups, no links
(authority / communication / acquaintance), goals are flat (no
sequence/choice/parallel plan operators).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


class OrganisationError(Exception):
    pass


@dataclass(frozen=True)
class Norm:
    kind: str            # "obligation" | "permission"
    role: str
    mission: str
    deadline: int | None = None


class Organisation:
    def __init__(self, spec: dict):
        s = spec["structural"]
        self.group: str = s["group"]["name"]
        self.cardinality: dict[str, tuple[int, int]] = {
            r: (c.get("min", 0), c.get("max", 99)) for r, c in s["group"]["roles"].items()}
        self.compatible: set[frozenset[str]] = {frozenset(p) for p in s.get("compatibility", [])}

        f = spec["functional"]
        self.goal_trigger: dict[str, str] = {g: d["achieved_by"] for g, d in f["goals"].items()}
        self.missions: dict[str, list[str]] = f["missions"]

        self.norms: list[Norm] = [Norm(n["type"], n["role"], n["mission"], n.get("deadline"))
                                  for n in spec["normative"]]
        self.protocol_roles: dict[str, dict[str, list[str]]] = spec["protocols"]
        self.sanctions: dict = spec.get("sanctions", {})

        self.capabilities: dict[str, set[str]] = {}   # agent -> roles it is able to play
        self.assignment: dict[str, set[str]] = {}     # agent -> roles it plays now
        self.suspended: set[str] = set()

    @classmethod
    def from_yaml(cls, path: str | Path) -> Organisation:
        return cls(yaml.safe_load(Path(path).read_text()))

    # --- structural ------------------------------------------------------
    def register(self, agent: str, capabilities: set[str]) -> None:
        self.capabilities[agent] = set(capabilities)
        self.assignment.setdefault(agent, set())

    def holders(self, role: str) -> list[str]:
        return sorted(a for a, rs in self.assignment.items() if role in rs)

    def roles_of(self, agent: str) -> set[str]:
        return set(self.assignment.get(agent, set()))

    def can_adopt(self, agent: str, role: str) -> str | None:
        """Return the reason the adoption is refused, or None if it is allowed."""
        if role not in self.cardinality:
            return f"unknown role {role}"
        if agent in self.suspended:
            return f"{agent} is suspended"
        if role not in self.capabilities.get(agent, set()):
            return f"{agent} is not able to play {role}"
        if len(self.holders(role)) >= self.cardinality[role][1]:
            return f"role {role} is full"
        for other in self.roles_of(agent) - {role}:
            if frozenset((role, other)) not in self.compatible:
                return f"{role} is not compatible with {other}"
        return None

    def adopt(self, agent: str, role: str) -> None:
        reason = self.can_adopt(agent, role)
        if reason:
            raise OrganisationError(reason)
        self.assignment[agent].add(role)

    def leave(self, agent: str, role: str) -> None:
        self.assignment.get(agent, set()).discard(role)

    def missing_roles(self) -> dict[str, int]:
        """Roles below their minimum cardinality (the group is not well formed)."""
        return {r: lo - len(self.holders(r)) for r, (lo, _) in self.cardinality.items()
                if len(self.holders(r)) < lo}

    def find_replacement(self, role: str) -> str | None:
        # Prefer agents that are free (no role yet), then by name.
        candidates = sorted(self.capabilities, key=lambda a: (len(self.roles_of(a)), a))
        for agent in candidates:
            if role not in self.roles_of(agent) and self.can_adopt(agent, role) is None:
                return agent
        return None

    # --- interaction link -------------------------------------------------
    def may_play(self, agent: str, protocol: str, position: str) -> bool:
        allowed = self.protocol_roles.get(protocol, {}).get(position, [])
        return bool(self.roles_of(agent) & set(allowed))

    # --- normative ----------------------------------------------------------
    def obligations(self) -> list[Norm]:
        return [n for n in self.norms if n.kind == "obligation"]
