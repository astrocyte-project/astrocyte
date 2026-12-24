# ADR-019: The Catalog — What Is Known About an Application

## Status

Accepted. Six applications are in it, and an entry can name one. How an application is
run was added by [ADR-021](ADR-021-running-an-application.md).

## Context

[ADR-018](ADR-018-service-entries.md) describes a service in one entry and requires an
answer to every question about it. Several of the answers are the same wherever an
application runs: the port it listens on, the page that says it is well, what has to be
in a backup, and whether it supports OpenID Connect. Every deployment would look them up
again, and a wrong backup list is noticed on the day it is needed.

ADR-018 left room for a second half, the catalog, and said an entry must be able to do
without it.

## Decision

### One file per application, shipped with Astrocyte

`src/astrocyte/registry/catalog/<name>.yaml`, read and checked by the same models as an
entry. The name of the file is the name an entry gives in `app`. There is no index: the
directory is the list, and `aios services catalog` prints it.

### It answers for the application, never for the deployment

| The catalog knows | Only the entry says |
|---|---|
| name, description and icon | which machine |
| port | its name under the domain, and who can reach it |
| what to back up, and how | **who signs people in** |
| the health page | tunnels |
| which sign-ins it offers | where it stands on the portal |

Sign-in stays a decision of the deployment. The catalog only refuses one that the
application does not offer: `openid-connect` for Home Assistant is a mistake the check
can find before anybody tries to sign in.

An entry with an `app` is run by Astrocyte unless it says otherwise.

### Filled in once, before the checks

What an entry leaves out is put in as the file is read. The checks and every reader then
see a whole entry, and none of them asks the catalog. A reader cannot forget it, and
nothing changes for an entry that names no application.

**A part is taken whole or not at all.** An entry with a backup of its own keeps exactly
that one. Mixing two lists would leave nobody sure what is saved.

The published JSON Schema says the same as the check: those parts are required when
there is no `app`. A test holds the two together.

### Facts are tried, and say against which version

Each file names the version it was `checked` with: its sources were read, and the
application was started and its health page asked. It is not a version to run.
Applications change: SilverBullet's third version has another data folder and offers
OpenID Connect, and the page older guides ask for its health now redirects until it is
set up.

### How an application is run is not in it yet

> **Amended 2026-12-24**: it is now, as the key `run`
> ([ADR-021](ADR-021-running-an-application.md)).

Images, volumes, companion databases and secrets have no reader until something here
runs an application (#129, #45). Written down before that, they would age unseen: nothing
would fail when one is wrong. They join these files together with their first reader, as
more keys, which breaks no entry.

## Consequences

### Positive Consequences

- The shortest entry says what only the deployment can decide, and nothing else.
- What to back up is written once, by somebody who read the application's own
  documentation, and corrected in one place.

### Negative Consequences

- An entry no longer shows everything about its service. `aios services check` accepts
  it, and the catalog has to be read beside it.
- A new release can change a deployment's backup list or health page without its file
  changing. The changelog has to name each such change.
- Every file has to be tried again as its application moves on.

### Risks and Mitigations

- **Risk**: a deployment runs an application in a way the catalog does not expect, such
  as another database, and its backup misses data.
- **Mitigation**: the parts say what they are for, an entry can replace each, and a
  backup counts only once it has been restored (ADR-016).

## Alternatives Considered

### Take another project's application list

**Pros**: hundreds of applications at once.
**Cons**: they describe how to start a container for one platform, and say nothing about
what must be saved or who signs people in.
**Why Not Chosen**: those two are what an entry needs most. Six that were tried are worth
more here than hundreds that were not.

### Let an entry inherit and change single items

**Pros**: shorter overrides.
**Cons**: needs rules for adding to a list, replacing an item and removing one.
**Why Not Chosen**: a part is a few lines. Writing it out is clearer than a rule.

### Print the filled-in entry into the deployment's file

**Pros**: everything is visible, and an update never changes it.
**Cons**: it is a copy, which is what the catalog is there to avoid.
**Why Not Chosen**: a correction would reach nobody.

## Related Decisions

- ADR-016: Direction (what, never how; proven, then moved)
- ADR-017: Sign-in (the choices an entry has)
- ADR-018: Service Entries (the half this one completes)

## Notes

- Immich was left out of an earlier plan as too heavy for a Raspberry Pi. An entry says
  which machine runs it, so that is no longer a reason.
- Guide: [`docs/service-entries.md`](../service-entries.md#from-the-catalog).
