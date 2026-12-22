"""Microgrid scenario: cover a 50 kW shortfall with a Contract Net.

Cast:
  grid_ctrl   coordinator
  pv_roof     producer, reliable
  pv_parking  producer, cheapest, but never delivers, and once tries to
              open its own side deal with the battery (it is not a coordinator)
  battery     storage
  pv_backup   able to be a producer, but has no role at the start

What should happen:
  1. pv_parking's side-deal cfp is blocked (regimentation, violation #1).
  2. grid_ctrl awards pv_parking and pv_roof.
  3. pv_parking misses its delivery deadline (enforcement, violation #2).
  4. pv_parking is suspended; the producer role drops below its minimum,
     so the monitor gives it to pv_backup (reorganisation).
  5. grid_ctrl opens a second round for the missing power, now with pv_backup.

Run:  python scenarios/microgrid.py
"""
from pathlib import Path

from regula.agents import Agent, Coordinator, Supplier
from regula.monitor import Monitor
from regula.organization import Organisation

SPEC = Path(__file__).resolve().parent.parent / "specs" / "microgrid.yaml"


def build() -> tuple[Monitor, list[Agent]]:
    org = Organisation.from_yaml(SPEC)
    agents = [
        Agent("grid_ctrl", {"coordinator"}, Coordinator(need_kw=50)),
        Agent("pv_roof", {"producer"}, Supplier(capacity_kw=30, price=0.12)),
        Agent("pv_parking", {"producer"}, Supplier(capacity_kw=25, price=0.10,
                                                   reliable=False, rogue_at=0)),
        Agent("battery", {"storage", "producer"}, Supplier(capacity_kw=40, price=0.15)),
        Agent("pv_backup", {"producer"}, Supplier(capacity_kw=20, price=0.13)),
    ]
    for a in agents:
        org.register(a.name, a.capabilities)
    for name, role in [("grid_ctrl", "coordinator"), ("pv_roof", "producer"),
                       ("pv_parking", "producer"), ("battery", "storage")]:
        org.adopt(name, role)
    return Monitor(org, sanction_threshold=2), agents


def run(steps: int = 10) -> tuple[Monitor, list[Agent]]:
    monitor, agents = build()
    for t in range(steps):
        for agent in agents:
            agent.step(monitor, t)
        monitor.tick(t)
    return monitor, agents


if __name__ == "__main__":
    m, agents = run()
    for event in m.log:
        print(event)
    print("\nroles at the end:", {a: sorted(r) for a, r in m.org.assignment.items()})
    print("violations:", dict(m.violations))
    print("kW delivered:", agents[0].policy.covered_kw)
