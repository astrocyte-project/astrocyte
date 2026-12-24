# ADR-018: Service Entries — One Description per Service

## Status

Accepted. The entry, its checks and `aios services check` are built, and the front
door's sites and the portal's list are rendered from it. The catalog is
[ADR-019](ADR-019-application-catalog.md). The other readers follow (see Notes).

## Context

[ADR-016](ADR-016-direction-and-graduation.md) puts one description per service at
the core of the system: the front door, the portal, the sign-in, the backups and the
agents read it, and none keeps a list of its own. It did not fix the format.

The reference deployment already has a list like it. It grew out of the portal: one
entry per page a person opens, with a name, a machine, a link and an upstream, from
which the portal and the front door's sites are rendered. It works, and shows what is
missing:

- It says nothing about sign-in or backup, so forgetting one looks the same as
  deciding against it. Several pages had no login, and nothing said whether that was
  meant.
- It describes *tiles*. A service that nobody opens has an entry only because it has
  a tile, and one without a tile is not there at all.
- An upstream repeats its machine's address, so moving a service means editing a URL.
- Parts of it are one platform's: a container's name, a portal program's widget.
- Its checks are half a hand-written JSON Schema and half a script beside it.

The 25 services in it also show what a format has to hold: devices that are only
reached, stacks that their own tool runs, scheduled jobs, connectors that only a
program calls, a service with an address of its own past the front door, and two
instances of one application on two machines.

## Decision

### One file, two halves

- **The entry** belongs to the deployment: which service, on which machine, under
  which name, for whom. One YAML file per deployment, outside this repository, named
  by `ASTROCYTE_SERVICES_FILE`.
- **The catalog** is generic and ships with Astrocyte: how an application is run, its
  port, what in it must be backed up and how, whether it supports OpenID Connect, how
  its health is read. An entry that names an application from it says less, and may
  override what it says.

An entry must be able to describe a service completely with no catalog, because most
services of a real deployment will not be in it. So the entry comes first.

### Services are a map, and the key is the identity

Services, machines and networks are maps, keyed by a short name that is also a valid
DNS label. The key is what a tunnel, a backup or an agent refers to; the display name
can change without breaking any of them. YAML quietly keeps the last of two equal
keys, which would drop a service unseen, so the loader refuses a key given twice.

### Every choice says `by`

`address`, `sign_in`, `backup` and `health` each hold one of several shapes, chosen by
the same key:

```yaml
sign_in: {by: front-door}
backup: {by: none, reason: It is built from a repository that is backed up.}
health: {by: job, job: updates, within_hours: 26}
```

One rule covers the whole format. It gives a schema in which each shape has exactly
its own keys, so `reason` is required with `none` and refused elsewhere, and an error
can name the choices.

### Decisions cannot be left out

`machine`, `run_by`, `sign_in`, `backup` and `health` are required. For sign-in and
backup "none" is an answer, with its reason written down. For health it is not: a
service nobody can tell is down is not finished. An address, tunnels and a tile are
optional, and leaving them out is the closed choice.

Once the catalog exists, naming an application in it may answer `run_by` and the
backup and health of its entry. Requiring them now and relaxing that later breaks no
file; the reverse would.

### An entry says what, not how

No key names a container, a unit or a runtime (ADR-016). `health: {by: state}` asks
the platform interface (#129) whether the service runs; `how: postgres` asks for a
consistent copy of a database. A test holds the published schema to this.

An address behind the front door is a machine and a port, not a URL. Moving a service
is then one changed word.

### Checked in two layers, by one program

- pydantic models, frozen, with unknown keys refused. The JSON Schema is printed from
  them by `aios services schema`; there is no second copy to keep.
- What a schema cannot say: names are unique, an address belongs to one service, and
  every machine, network and group that is named exists.

`aios services check` reports every problem at once, each as one line that says where
it is and what to write instead. It reads the file and nothing else, so it runs in a
deployment's CI.

### Readers get files, written by a command

`aios services render` writes what another program reads: the sites Caddy imports and
the list Homepage shows. It is text made from the entries alone, printed or written to
a file, and it touches no running service. The deployment decides when to apply it, and
sees the difference first.

- **A page that needs the front door's sign-in is closed until there is one** (#132).
  Its site answers 503. Publishing it with a warning would open exactly the pages that
  have no login of their own.
- **Every site carries its own client ranges**, from the entry's `reach`, inside the
  front door's list (ADR-015).
- **What only one portal program understands is not in an entry.** Homepage's widgets
  stand in a file beside the entries, keyed by service. The container whose state a tile
  showed is replaced by the entry's health page, which works for a service on any
  machine and names no platform.

### Secrets are references

No key takes a secret, and an address that carries a user name or password is refused.
Where a later part needs one, it will name a secret and not hold it.

### Versioned

`version: 1` is required, and another version is refused. Adding an optional key keeps
the version. Removing one, or changing what one means, takes the next.

## Consequences

### Positive Consequences

- One place answers where a service is, who gets in, what is saved and how it is
  watched.
- A service without a sign-in or backup decision cannot be added by accident.
- The front door, the portal, the sign-in and the backups can be built separately
  against one agreed format.

### Negative Consequences

- Adding a small service means answering five questions.
- One file for a deployment grows long. Splitting it later is a change to the loader,
  not to the format.
- Until the renderers exist, a deployment that writes this file has it beside the
  configuration it will replace.

### Risks and Mitigations

- **Risk**: an entry says one thing and the machine does another.
- **Mitigation**: each reader is finished only when the list it replaces is deleted
  (ADR-016), and tunnels are measured before they are enforced (#130).

- **Risk**: reasons for "none" become a formality.
- **Mitigation**: they are text in a file under review, next to the service they
  excuse.

## Alternatives Considered

### Labels on containers

**Pros**: the description sits with the service; several proxies and portals read
them already.
**Cons**: only for containers, on one runtime, on the machine that asks. Devices,
jobs, and services on other systems have nowhere to put them.
**Why Not Chosen**: most of the reference deployment's services are not containers on
one machine.

### One file per service

**Pros**: small files and small diffs.
**Cons**: the checks are about the whole (unique names, addresses, references), and
reading a deployment means opening every file.
**Why Not Chosen**: one file is easier to read and to pass to a program. It can be
split later without changing an entry.

### Extend the deployment's list as it is

**Pros**: nothing to convert.
**Cons**: it is a list of tiles, tied to one portal and one container runtime.
**Why Not Chosen**: it was the proof. This is the part that graduates.

### A hand-written JSON Schema

**Pros**: usable without Python.
**Cons**: a second definition beside the models, and it cannot hold the checks that
matter most.
**Why Not Chosen**: the models print one.

## Related Decisions

- ADR-014: Agent Actuation Safety Policy (agents will act on what is declared here)
- ADR-015: Ingress and TLS (the front door these entries will configure)
- ADR-016: Direction (one entry per service; what, never how)
- ADR-017: Sign-in (the choices `sign_in` offers)

## Notes

- The guide is [`docs/service-entries.md`](../service-entries.md).
- Built next, each reading this format: the platform interface (#129), deployment-wide tunnels and expiry (#130), sign-in (#132), the backups (#29,
  #30).
- The format was tried on the reference deployment's own list before it was fixed: all
  25 services fit. What had no place was the portal's: a container to show the state
  of, and widgets. "Readers get files" above settles both. Rendered from those entries,
  the front door's sites have the same names and upstreams as the ones they replace.
- Its real entries then asked for one more word: `how: mongodb`, for a network
  controller that keeps its data in MongoDB.
