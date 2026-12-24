# ADR-021: Running an Application — The Version and the Passwords Are Yours

## Status

Accepted. Amended the same day with [Home Assistant](#amendment-home-assistant-and-files-of-your-own),
and with it all six of the catalog's applications can be run.

## Context

[ADR-019](ADR-019-application-catalog.md) says what is known about an application, and
left out how one is run until something here could run it.
[ADR-020](ADR-020-platform-interface.md) built that something. This joins the two.

Applications differ in what they need beside them. Nextcloud wants a database, a cache
and a second copy of itself for background jobs. Miniflux takes its database password
only inside an address. Three of them belong to whoever opens them first.

## Decision

### The catalog says how, the entry says which and where

`run` in a catalog file has the containers, in the words of the platform interface, the
one that `opens` at the application's port, and the secrets between them. An entry adds
what only it can know:

| In the catalog's text | Comes from the entry |
|---|---|
| `{version}` | `version` |
| `{url}`, `{host}` | its name under the domain |
| `{address}` | the IP address of its machine, where the front door finds it |

So Nextcloud's links are right from its first start, without anybody typing its address
a second time.

### The deployment picks the version

`version` in an entry has no default. The check accepts an entry without one, since
another tool may run the service, and `start` refuses it and names the version that was
tried. An update of Astrocyte then never updates an application: a changed version is a
change in the deployment's own file, which it can review and a tool can propose.

**What stands beside an application is the catalog's**: the database and the cache. A
database keeps its major version, because a newer one does not read the old one's files.
Moving to another needs a migration, which is a change of its own.

### Passwords: made, or asked for

- **Between containers, Astrocyte makes them**, when the service first starts. They stay
  when the service is removed, as its data does: a new password would not open the old
  database.
- **For a person, it asks**, with `aios services secret`. It cannot make one, because it
  could not tell anybody: no secret is ever read back (ADR-020). `start` refuses until
  they are there.

### Nobody else gets in first

- **Nextcloud, Miniflux** get their first account when they are installed.
- **Vaultwarden** takes no sign-ups. People are invited from its admin page.
- **Immich, SilverBullet** have no way to be set up without a visitor. `start` says to
  open them right away.

### Started where it belongs, and well when its page answers

`aios services start` runs on the machine the entry names, which has to say which one it
is (`ASTROCYTE_MACHINE`). It makes the service answer at the address the front door uses
and nowhere else, waits until the containers run **and** the health page answers, and
fails if they do not.

`stop`, `remove`, `status` and `logs` need no entry: a service can be stopped after its
entry is gone.

### A workload can carry files

`files` in a container is a path and its text. Nextcloud notes the names it answers to
when it is installed and never again, so an entry with a new address would leave it
refusing every request. A script of a few lines sets them at each start. They can be read
and run inside, not changed, and are no place for a secret.

### Amendment: Home Assistant, and files of your own

Home Assistant (#45) needed three things the others did not.

**The machine's own network.** It finds devices by asking everybody around it. A container
can say `network: machine`, and a platform that cannot offer that refuses, before anything
starts: on macOS and Windows containers run in a virtual machine. What it costs is said
plainly: such a service answers at every address of the machine, not only where the front
door looks, and at its own port only.

**Files that belong to the deployment.** Automations and dashboards are written by hand
and kept under version control. `files` in an entry says where the application looks for
one, and where it is, beside or below the entries' own file. A folder stands for all that
is in it. The application can read them and not change them, and starts again when one
changes. They are for text without secrets, as the entries are.

**To be told about the front door.** Home Assistant refuses what a proxy passes on until
it is told to trust it, which nobody can do through a front door that is refused. So a new
installation starts with a configuration that trusts one **on the same machine**. It is
written once, and is its owner's from then on.

- Since version 2026.8 Home Assistant keeps this setting itself. It takes it from the file
  on trial, and drops it if no administrator confirms it within five minutes. The setting
  is therefore stored as well, in the form older versions used, which counts as confirmed.
- It then asks for its lines to be taken out of the file. They are marked, and the next
  start does that. Nothing else in the file is touched.

A container can also have `seconds_to_stop`: Home Assistant closes a database first, and
Docker would end it after ten.

Left out until somebody needs it: a device of the machine, such as a USB radio.

## Consequences

### Positive Consequences

- An application with its database is one entry and one or two commands.
- No password is in a file somebody writes.

### Negative Consequences

- Every catalog file has more that can age. It is tried again with each `checked`.
- A password the application stores itself, such as Nextcloud's first one, counts at its
  installation only. Later it is changed in the application.
- `host` in an entry has to be an IP address when Astrocyte runs the service and its
  machine is known by a name.

### Risks and Mitigations

- **Risk**: the secrets are lost and the data is not, and the database refuses its
  application.
- **Mitigation**: a backup of a service has to include them (v0.5).

- **Risk**: a service on another machine than the front door can be reached past it, by
  whoever reaches that address.
- **Mitigation**: the machine's firewall lets only the front door in. An entry with
  `sign_in: {by: front-door}` depends on it (ADR-017).

- **Risk**: a new version is started without a copy of the data to go back to.
- **Mitigation**: none yet. A backup before an update belongs to v0.5.

## Alternatives Considered

### The catalog's version as the default

**Pros**: a shorter entry.
**Cons**: an update of Astrocyte would update databases of photos and passwords, unasked.
Nextcloud refuses to skip a major version, so a late update would stop it.
**Why Not Chosen**: one line in the entry is a small price.

### One database for all applications

**Pros**: less memory, one dump.
**Cons**: Immich needs its own build of PostgreSQL. An update, a restore or a removal of
one application would touch the others.
**Why Not Chosen**: a small PostgreSQL costs little, and each service can be moved whole.

### Make every password, and show it once

**Pros**: nothing to ask for.
**Cons**: it ends up in a terminal's history or a log, and is lost if nobody looked.
**Why Not Chosen**: whoever needs a password has a place to keep it.

## Related Decisions

- ADR-016: Direction (an entry says what, never how)
- ADR-017: Sign-in
- ADR-018, ADR-019: Service entries and the catalog
- ADR-020: The platform interface, to which this adds `files`, `network`,
  `shared_memory_mb` and `seconds_to_stop`

## Notes

- Tried on 2026-12-24 with Miniflux 2.3.7, Nextcloud 35.0.4, Immich 4.0.1, SilverBullet
  3.0.1 and Vaultwarden 1.38.0, each started, opened and removed. Nextcloud was started
  again on its old data and at another address.
- Home Assistant 2026.12.3 the same day: new, with files of its own, and updated from
  2026.6.4.
- Nextcloud and Immich trust what a proxy says about a client from 172.16.0.0/12, where
  Docker puts its networks. With other ranges they see the front door instead of the
  person.
