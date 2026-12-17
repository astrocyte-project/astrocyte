# ADR-016: Direction — a Closed Bubble, Proven First on the Reference Deployment

## Status

Accepted

## Context

Astrocyte set out with four pillars: unified search, an Ops Agent, atomic
backup and zero-trust networking. [ADR-010](ADR-010-rv-reference-deployment.md)
then made a motor coach the reference deployment, and the project delivered what
the coach needed first: telemetry, safe control and, later, a front door
([ADR-015](ADR-015-ingress-and-tls.md)).

By the end of 2026 the reference deployment had gone further than the project.
Nightly backups with tested restores, remote access, deployment from a
declarative inventory, health alerts and access to personal data from an AI
assistant all work there. They were built one-off, in the deployment's own
private repository, while the Ops Agent milestone stood still. Three questions
followed:

- Is that one-off work the product, or a proof of it?
- If it is a proof, how does a proven piece become part of Astrocyte without
  living in two places?
- Is the order of the roadmap still right?

The field moved too. The README called comparable systems "launchers". By
December 2026 that was out of date: umbrelOS ships an MCP server through which
agents install apps and manage files, and a search that finds things by
description; Olares ships an assistant and a CLI made for agents. Being
MCP-first, or having a smart search, no longer sets a project apart.

## Decision

### What Astrocyte is

**A closed bubble for the things a person runs themselves, with named tunnels to
the outside world where they are needed.**

| Part | What it means |
|------|---------------|
| **Inside** | Services, data, models, agents, and physical systems |
| **The wall** | One front door ([ADR-015](ADR-015-ingress-and-tls.md)) and one sign-in ([ADR-017](ADR-017-sign-in.md)), closed by default |
| **Tunnels** | Each has a name, a direction (in or out), who or what may use it, and a way to close it |
| **The copy outside** | Encrypted, and proven by restoring it |

It is for other people to install, not only for its maintainer.

What it offers that others do not:

- agents that act under a safety policy, with a person's approval
  ([ADR-014](ADR-014-actuation-safety-policy.md)), on things that matter:
  backups and the network, not only apps;
- backups that count only once they have been restored;
- physical systems, through Home Assistant and RV-C;
- the machines a person already has, not one new appliance.

### How a piece gets in: proven, then moved

The reference deployment is the proving ground. A capability may be built there
one-off, to learn what it should be. It then **graduates**, in this order:

1. It has run on the reference deployment, and its failure drill or restore
   drill has passed.
2. Its general part is built here. The deployment's own data (names, addresses,
   lists, secrets) stays with the deployment.
3. The reference deployment runs Astrocyte's version.
4. The one-off copy is deleted. **Until then the piece has not moved.**

The front door is the worked example: the proxy, its image and its rules are
Astrocyte's; the list of pages belongs to the deployment.

Something that is already understood may skip the proof and be built here from
the start. Sign-in does (ADR-017).

### One entry per service

The core of the system is a description of each service, one entry each, from
which the rest follows: its address, its sign-in, its tunnels, what is backed
up, how its health is judged, and which machine runs it. The front door, the
portal, the backups and the agents read the entries; none keeps a list of its
own. This is #15, and it comes before the Ops Agent: an agent needs something
declared to operate on.

Tunnels are **recorded** first, then **measured**, and only then **enforced**.

### Machines and platforms

- A deployment is several machines, each with a role.
- Astrocyte **installs on Linux** for now. It is **built so that macOS and
  Windows can follow**:
  - entries say *what* a service needs, never *how* one platform does it;
  - everything that touches the platform (run a service, schedule a job, keep a
    secret, read health) goes through one interface, with one implementation per
    platform. Code outside an implementation does not call `docker`, `systemctl`
    or their like;
  - a second, in-memory implementation is used by the tests, so the interface is
    real before a second platform exists.
- A machine of **any** system can **join** from the start: reached through the
  front door, watched and backed up, without Astrocyte being installed on it.

### Terrella is a service Astrocyte manages

[Terrella](https://github.com/terrella-project/terrella) runs a personal AI
stack: local models, a gateway to paid ones, and a ledger of what they cost.
**Astrocyte is the operating system; Terrella is a service on it.**

| | Terrella | Astrocyte |
|---|---|---|
| Models, the gateway, routing, spend | owns | uses, through the gateway |
| Address, sign-in, tunnels, backup, health | is given them | owns, from Terrella's entry |
| Its own containers and configuration | owns | does not render them; calls Terrella's CLI |
| Agent tools | for its own stack | for the whole deployment |
| Several machines | where models run | which machine runs which service |

So an entry can describe a service that Astrocyte runs itself, and one whose own
tool runs it. Astrocyte works without Terrella; `ModelRouter`
([ADR-013](ADR-013-multi-node-topology.md)) then talks to a model runtime
directly.

### The order

| Milestone | Delivers | Starts when |
|-----------|----------|-------------|
| **v0.4 — Service entries & sign-in** | One entry per service drives the front door; one sign-in | now; sign-in needs its second factors and a durable disk (ADR-017) |
| **v0.5 — Backups proven by restore** | The deployment's backups run on Astrocyte, and a restore passes | the one-off backups have an off-site copy and have passed their restore drills |
| **v0.6 — Ops Agent** | An agent proposes a change, a person approves it, it is applied, checked, and undone if it fails | v0.4 and v0.5 |
| **v0.7 — Unified search** | One question answered from several services | v0.6 |
| **v1.0 — Clean install & polish** | Astrocyte installs on an empty machine with nothing from the reference deployment | grows with every milestone from v0.4 on |

The order is by gates, not dates.

## Consequences

### Positive Consequences

- The work already proven becomes the project's, instead of competing with it.
- Each capability arrives having survived real use and a drill.
- Backups, the part people miss most when it is missing, stop being last.
- One description per service removes the lists that drift apart.

### Negative Consequences

- A release stands between a change here and the reference deployment, so work
  is slower than one-off work.
- Moving a piece is often a rewrite of its general part, not a copy. Backups are
  the largest case.
- The platform interface costs something before a second platform needs it.

### Risks and Mitigations

- **Risk**: a product that fits only the reference deployment.
- **Mitigation**: the clean install runs as a scheduled test from v0.4 on, on an
  empty machine, with none of the deployment's data.

- **Risk**: a piece lives in both places for good.
- **Mitigation**: deleting the one-off copy is part of graduating, and the issue
  stays open until it is done.

- **Risk**: private details reach this public repository with a piece.
- **Mitigation**: only the general part moves; examples use documentation
  addresses and role names (ADR-010).

- **Risk**: the approval flow has had little real use, and v0.6 rests on it.
- **Mitigation**: give it real use before then (#48).

## Alternatives Considered

### Narrow Astrocyte to the coach node

**Pros**: small, already working, little to build.
**Cons**: leaves every other capability one-off and private, and gives up the
vision the project was started for.
**Why Not Chosen**: the one-off work was done to prove the product, not to
replace it.

### Keep the old order: agent, search, then backup

**Pros**: no change to milestones; the most visible features first.
**Cons**: the agent would have nothing declared to operate on, search is where
others are strongest, and a restore that works is worth more than either.
**Why Not Chosen**: the reference deployment showed the dependencies run the
other way.

### Merge Terrella into Astrocyte

**Pros**: one project, one installer.
**Cons**: Terrella is useful on a workstation alone; the two have different
licences and runtimes; a merged project would be harder to adopt in part.
**Why Not Chosen**: a service with a clear line around it gives the same result.

### Support Linux only, for good

**Pros**: simplest; no platform interface.
**Cons**: closes the door on machines people already own.
**Why Not Chosen**: keeping the door open is cheap now and expensive later.

## Related Decisions

- ADR-001: Base Platform (amended: several machines, the platform interface)
- ADR-005: Zero-Trust Networking (amended: the tailnet is a choice; tunnels)
- ADR-010: RV Reference Deployment (amended: graduation, the new milestones)
- ADR-013: Multi-Node Topology (amended: roles; the model gateway)
- ADR-014: Agent Actuation Safety Policy
- ADR-015: Ingress and TLS
- ADR-017: Sign-in

## Notes

- Tracking: the epic #11.
- The field was read from the projects' own pages on 2026-12-17
  ([umbrelOS](https://umbrel.com/support/ai/connecting-ai-agents),
  [Olares](https://github.com/beclab/Olares)); neither was installed.
- The choices for search in ADR-002 and ADR-003 are to be looked at again when
  v0.7 starts, not before.
