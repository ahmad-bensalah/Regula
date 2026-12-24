<p align="center">
  <img src="assets/regula-logo.svg" alt="Regula logo: five agents around a shield; every link between them passes through the centre, and one agent, drawn dashed in red, has been suspended" width="168">
</p>

<h1 align="center">Regula</h1>

<p align="center">
  A control layer for LLM-based multi-agent systems:<br>
  explicit protocols, social commitments and an organisation that can change while it runs.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/FIPA-ACL%20%C2%B7%20Contract%20Net-6B46C1" alt="FIPA ACL and Contract Net">
  <img src="https://img.shields.io/badge/commitments-Singh-C05621" alt="Singh commitments">
  <img src="https://img.shields.io/badge/organisation-MOISE%2B%20style-0F766E" alt="MOISE+ style organisation">
  <a href="https://github.com/ahmad-bensalah/Regula/actions/workflows/ci.yml"><img src="https://github.com/ahmad-bensalah/Regula/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/tests-17-2F855A?logo=pytest&logoColor=white" alt="17 tests">
</p>

<p align="center">
  <a href="#a-microgrid-short-of-50-kw">Scenario</a>
  ·
  <a href="#architecture">Architecture</a>
  ·
  <a href="#the-three-models">Models</a>
  ·
  <a href="#an-llm-as-a-policy">LLM policy</a>
  ·
  <a href="#local-setup">Local setup</a>
  ·
  <a href="#limits">Limits</a>
</p>

<br>

Agent frameworks built on LLMs mostly use one kind of interaction: a
manager splits a task and delegates the parts. The organisation is fixed
in code. The guardrails check one input or one output at a time. Nothing
answers the questions that matter once agents negotiate with each other.
May this agent make this offer, in this role, at this point of the
negotiation? Did it keep its promise? Who takes over its role if it fails?

Regula puts every message between agents through a monitor. The monitor
checks the message against three explicit models: an interaction
protocol, the commitments the agents made by speaking, and an
organisation of roles, missions and norms. It blocks what it can prevent,
sanctions what it can only detect afterwards, and reorganises the group
when an agent is removed from its role.

## A microgrid short of 50 kW

<p align="center">
  <img src="assets/scenario.svg" alt="Three panels. Step 1, t=0: pv_parking, a producer, sends a call for proposals to the battery; the monitor blocks it because producers may not start negotiations; violation 1. Step 2, t=1 to 4: pv_parking won the round with the cheapest offer, committed to 25 kW by t=3, delivered nothing, and the commitment is violated at t=4; violation 2, suspended. Step 3, t=4 to 7: the group needs two producers, so the monitor gives the producer role to the free agent pv_backup; the coordinator opens a second round for 20 kW; 50 of 50 kW covered." width="900">
</p>

The panels are the real output of `python scenarios/microgrid.py`. The
coordinator `grid_ctrl` runs a Contract Net with the producers and the
battery. `pv_parking` first tries to open its own side deal with the
battery. Its role does not allow it to start a negotiation, so the
message is blocked and the battery never sees it. It gets a warning, and
its reputation falls from 1.0 to 0.7. Its offer is still the cheapest, at
0.10, but weighed by reputation it counts as 0.14. So the coordinator
takes `pv_roof` first, then `pv_parking` for the rest. `pv_parking`
delivers nothing. Its commitment is violated at t=4, its second
violation, and the monitor suspends it.

The organisation asks for at least two producers. The monitor looks for
an agent that can play the role and gives it to `pv_backup`, which had no
role yet. It is preferred to the battery, which could also produce but
already stores. The coordinator learns of the broken commitment from the
monitor and opens a second round for the missing 20 kW:

```
t=0  blocked     pv_parking  cfp -> battery: no role of pv_parking may be initiator in contract-net
t=0  violation   pv_parking  #1 regimentation: no role of pv_parking may be initiator in contract-net
t=0  warning     pv_parking  reputation 0.70, suspension at 2 violations
t=1  delivered   grid_ctrl   [round-1] grid_ctrl -> pv_roof: accept-proposal {}
t=1  delivered   grid_ctrl   [round-1] grid_ctrl -> pv_parking: accept-proposal {}
t=2  delivered   pv_roof     [round-1] pv_roof -> grid_ctrl: inform-done {}
t=4  violation   pv_parking  #2 commitment violated: C(pv_parking, grid_ctrl, accept(round-1), {'kw': 25, ...})
t=4  sanction    pv_parking  suspended, leaves ['producer']
t=4  reorganise  pv_backup   adopts producer (was pv_parking)
t=5  delivered   grid_ctrl   [round-2] grid_ctrl -> pv_backup: cfp {'kw': 20.0}
t=6  delivered   grid_ctrl   [round-2] grid_ctrl -> pv_backup: accept-proposal {}
t=7  delivered   pv_backup   [round-2] pv_backup -> grid_ctrl: inform-done {}
```

## At a glance

<p align="center">
  <img src="assets/architecture.gif" alt="Animated diagram, How Regula Keeps Agents to Their Word: A control layer for LLM multi-agent systems: protocols, commitments and an organisation." width="900">
</p>

This animation follows one message from an agent to its receiver. The agent's policy, a set of rules or an LLM, only proposes what to say. Regula checks that the sender's role allows it and that the speech act is legal in the conversation, then tracks the promises it creates. At each tick the monitor finds late promises and missed duties, lowers the agent's reputation, and sanctions it; at the threshold its roles go to another capable agent. The detailed design is in the next section.

## Architecture

<p align="center">
  <img src="docs/architecture.svg" alt="Agents with a rule or LLM policy send FIPA-ACL messages to the monitor. The monitor checks 1 the organisation, 2 the protocol and 3 the commitments. If all checks pass, the message reaches the receiver's inbox; if one fails, it is blocked. Blocked messages and deadlines missed at each tick add to a violation count per agent; after a warning, at the threshold the agent is sanctioned, suspended and its roles handed over, which changes the organisation." width="900">
</p>

Two classic ways to make agents follow rules work side by side.
**Regimentation** stops a message before it is delivered: the sender
plays no role that may say it, or the speech act is not legal in the
conversation's state, or it refers to a promise that does not exist.
**Enforcement** handles what cannot be stopped in advance: at each tick
the monitor looks for commitments past their deadline and for
obligations not done in time. Both add to the agent's violation count
and lower its reputation. Sanctions are graded. The first violation
brings a warning. At the suspension threshold, 2 by default, the agent
is suspended, it leaves its roles, and the monitor hands each role to
another capable agent. Reputation is public, from 0 to 1. It falls by
0.3 per violation and rises by 0.05 per kept commitment. The
coordinator divides each offer's price by the supplier's reputation.
The thresholds and amounts are in the `sanctions:` section of the spec.

Agents never deliver messages themselves. A policy, written by hand or
backed by an LLM, only proposes what to say.

## The three models

| Model | Module | What it holds | What the monitor checks |
|---|---|---|---|
| Interaction | [`protocols.py`](regula/protocols.py), [`acl.py`](regula/acl.py) | FIPA-ACL messages; the Contract Net, and its iterated form, as a transition table, one state per (initiator, participant) | The speech act has a transition from the current state |
| Commitments | [`commitments.py`](regula/commitments.py) | `C(debtor, creditor, antecedent, consequent)`, from conditional to detached, then discharged, violated, cancelled or released | The speech act refers to an open commitment; deadlines at each tick |
| Organisation | [`organization.py`](regula/organization.py), [`specs/microgrid.yaml`](specs/microgrid.yaml) | Roles with cardinality and compatibility, missions and goals, obligations and permissions | The sender plays a role allowed in its protocol position; obligations done by their deadline |

The meaning of a speech act is the commitment it creates or changes:

| Speech act | Effect on the commitment |
|---|---|
| `propose` | creates `C(proposer, initiator, accept(conv), offer)`, conditional |
| `cfp` again, after a proposal | the old offer is released; the participant may send a revised one (Iterated Contract Net) |
| `accept-proposal` | detaches it, with a deadline |
| `reject-proposal` | the creditor releases it |
| `inform-done` | discharged |
| `failure` | violated |
| `cancel` by the debtor | cancelled; a violation if it was already detached |

The organisation is a YAML file in three parts, as in MOISE+, plus a
fourth one that links roles to protocol positions:

```yaml
structural:
  group:
    name: microgrid
    roles:
      coordinator: {min: 1, max: 1}
      producer:    {min: 2, max: 4}
      storage:     {min: 0, max: 2}
  compatibility:
    - [producer, storage]
normative:
  - {type: obligation, role: coordinator, mission: m_dispatch, deadline: 2}
protocols:
  contract-net:
    initiator:   [coordinator]
    participant: [producer, storage]
```

## An LLM as a policy

```python
from regula.agents import Agent
from regula.llm_policy import LLMPolicy

def complete(prompt: str) -> str:
    ...  # any model; it answers {"choice": <index or null>, "content": {...}}

Agent("grid_ctrl", {"coordinator"}, LLMPolicy(complete))
```

The prompt gives the agent its roles, its open commitments, its inbox and
a numbered list of the speech acts the monitor would accept now. The
model picks one. An answer that is not valid JSON, or that points to no
move, makes the agent stay silent for this step. The chosen message is
still checked by the monitor. Text in the inbox cannot add a move to the
list, because the list comes from the monitor, not from the model.

## Revised offers

With a price cap, the coordinator does not take expensive offers as they
are. It asks those suppliers for a revised offer under the cap, which is
the Iterated Contract Net. A supplier goes down to its floor price, or
refuses. After `max_iterations` rounds the remaining offers are
rejected. Asking again releases the old offer's commitment, so a
supplier is never bound by two prices.

```python
Coordinator(need_kw=40, max_price=0.12)
Supplier(capacity_kw=40, price=0.15, floor_price=0.11)   # revises to 0.12
Supplier(capacity_kw=40, price=0.16)                     # firm price: refuses
```

## Export to Moise

```bash
python -m regula.moise specs/microgrid.yaml -o specs/microgrid.moise.xml
```

This writes the organisation in Moise's XML format, which JaCaMo loads,
so the same organisation can be run on a reference platform. Roles,
cardinalities, compatibilities, missions and norms map directly. Two
things do not. The flat goals become one `sequence` plan, because Moise
needs a root goal. Norm deadlines stay as XML comments. The exported
file is in the repo: [`specs/microgrid.moise.xml`](specs/microgrid.moise.xml).
A test fails if it gets out of date.

## Variant A: the same microgrid on JaCaMo

[`jacamo/`](jacamo/) runs the microgrid on JaCaMo, the reference platform
for multi-agent systems, as a baseline for the LLM variants. It has three
parts:

- **Jason agents**: [`coordinator.asl`](jacamo/src/agt/coordinator.asl)
  and [`producer.asl`](jacamo/src/agt/producer.asl), used by the producers
  and the battery. The cast and the numbers are the ones in
  [`scenarios/microgrid.py`](scenarios/microgrid.py).
- **A CArtAgO artifact**, [`GridArtifact`](jacamo/src/env/microgrid_env/GridArtifact.java).
  It hosts the Contract Net and the logical clock. Each award is a
  commitment with a deadline in ticks. The artifact checks the deadlines at
  each tick and writes every event to `jacamo/log/events-<scenario>.csv`.
- **The Moise organisation**, [`microgrid.moise.xml`](jacamo/src/org/microgrid.moise.xml),
  exported by Regula from [`specs/microgrid.yaml`](specs/microgrid.yaml). A
  test fails if it no longer matches the exporter.

Two scenarios:

- **nominal**: every supplier keeps its promise. The first round awards
  25 kW to `pv_parking` and 25 kW to `pv_roof`, the two cheapest offers,
  and both deliver.
- **failure**: `pv_parking` confirms its 25 kW and never delivers. At the
  first tick past its deadline the artifact marks the commitment violated.
  The coordinator suspends `pv_parking`, `pv_backup` adopts the producer
  role in the Moise group, and a second round asks for the missing 25 kW.
  `pv_roof` offers the 5 kW it has left and `pv_backup` the other 20.

Moise checks the roles and their cardinalities. It does not suspend agents
or reorganise by itself, so those steps are in the coordinator.

```bash
cd jacamo && ./run.sh     # needs a JDK 21; runs both scenarios
```

## Where the ideas come from

| Source | Where it shows up |
|---|---|
| FIPA ACL, Contract Net and Iterated Contract Net Interaction Protocols | `acl.py`, `protocols.py` |
| Singh, *A social semantics for agent communication languages* (IJCAI-99 workshop) | `commitments.py` |
| Hübner, Sichman, Boissier: MOISE+ | `organization.py` and the YAML spec |
| Ferber: Agent-Group-Role | agents act only through the roles they hold in a group |
| Demazeau: Vowels (A, E, I, O) | Agents: `agents.py`. Environment: the microgrid, simulated. Interactions: protocols and commitments. Organisation: `organization.py` |
| Boissier et al.: Multi-Agent Oriented Programming | agent decisions kept apart from organisational control |

## Local setup

Python 3.10 or later.

```bash
git clone https://github.com/ahmad-bensalah/Regula.git
cd Regula
pip install -e ".[dev]"
python scenarios/microgrid.py
```

## Verification

```bash
pytest -q
ruff check .
```

There are 17 tests:
- the protocol refuses speech acts out of order;
- the commitment lifecycle and its deadline;
- role cardinality and compatibility;
- the whole scenario (block, sanction, reorganise, 50 kW covered);
- the LLM policy with a fake model;
- the Moise export;
- the Iterated Contract Net;
- graded sanctions and reputation.

On every push to `main` and every pull request, CI lints, runs the tests
and runs the scenario.

## Layout

| Path | Contents |
|---|---|
| [`regula/`](regula/) | Messages, protocol, commitments, organisation, monitor, agents, LLM policy, Moise export |
| [`specs/`](specs/) | The organisation of the scenario, in YAML and exported to Moise XML |
| [`scenarios/`](scenarios/) | The microgrid scenario |
| [`tests/`](tests/) | Unit and scenario tests |
| [`docs/`](docs/) | Architecture diagram |
| [`assets/`](assets/) | Logo and scenario drawing |

## Built with

Python, PyYAML, pytest, ruff and GitHub Actions. No agent framework: the
protocol, the commitments and the organisation are written out in full,
so each rule can be read and tested.

## Limits

- One protocol, the Contract Net, and one group. No sub-groups, and no
  MOISE+ links (authority, communication, acquaintance).
- Goals are flat. The MOISE+ plan operators (sequence, choice, parallel)
  are not modelled.
- A goal counts as reached when a speech act says so (`inform-done`), not
  when the environment changes.
- Reputation is one number per agent, kept by the monitor. Agents do not
  rate each other, and it does not depend on the kind of violation.
- Agents do not ask to change roles. Only the monitor reorganises.
- The monitor is central and trusted.

## Next steps

- Run the same scenario in JaCaMo (Jason, CArtAgO, Moise) with the
  exported organisation, to compare with a reference platform.
- Richer negotiation: `query-if`, and protocols written in a protocol
  language instead of a hand-written table.
- Let agents ask to adopt or leave a role, with the monitor accepting or
  refusing.
- With real LLM policies, measure how often messages are blocked and
  commitments broken, with and without the list of legal moves in the
  prompt.

## Context

Regula is a personal project by Ahmed Bensalah, a Data Engineering
student at the Faculty of Sciences of Sfax. It explores control of
LLM-based multi-agent systems through interaction protocols,
commitments and organisations.
