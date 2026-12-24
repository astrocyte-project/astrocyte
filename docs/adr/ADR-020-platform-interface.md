# ADR-020: The Platform Interface — One Place That Touches the Machine

## Status

Accepted. The interface and two implementations are built: Linux, and one in memory for
tests. Its first reader is the part of the catalog that says how an application is run
([ADR-021](ADR-021-running-an-application.md)), which also gave a container `files`,
`network`, `shared_memory_mb` and `seconds_to_stop`.

## Context

[ADR-016](ADR-016-direction-and-graduation.md) settled that Astrocyte installs on Linux
for now and is built so that macOS and Windows can follow. That holds only if one place
in the code knows how a machine runs a service, starts a job at night or keeps a secret.
So far nothing in Astrocyte does any of these: people and their own scripts do. This is
the last moment at which the rule costs nothing.

The reference deployment does all three today, one-off, on two systems. What went wrong
there is what the interface has to get right:

- A user's timers stopped when the user signed out, and nothing said so.
- A job's record of success was lost when the machine restarted, or when a failure
  followed it. Whether a backup is recent could then not be answered.
- One machine keeps no journal for a user, so a job's output was nowhere.
- A stack was started without one of its secrets, and failed somewhere unrelated.

## Decision

### One interface, `astrocyte.platform.Platform`

| It can | And says |
|---|---|
| `apply`, `stop`, `remove` a service | its `state` and `logs`, for each container |
| `schedule`, `unschedule` a job, or `run_now` | the last run, the last **success**, the output |
| `keep_secret`, `forget_secret` | which secrets there are, never what is in one |
| | what the machine is `missing` to do all this |

A **workload** is what runs for one service entry, and has its name: containers, with
their image, command, environment, data, ports, what they need first, and a check. A
**job** is a command, a time of day or an interval, and the longest it may take.

An implementation acts on the machine it runs on. How a decision made on one machine
reaches another is not settled here.

### What holds on every machine

- **`apply` describes, it does not command.** Applying the same again changes nothing. A
  container that is no longer in the description is gone afterwards.
- **`remove` keeps the data**, and nothing in the interface deletes any. An agent will
  hold this interface one day (ADR-014); the one step that cannot be undone is not in it.
- **Only the machine itself reaches a port**, unless its address is given. The front door
  is how others get in (ADR-015). A container on the machine's own network is the
  exception.
- **A secret arrives as a file.** The container or job gets a variable with the file's
  path, which most images support (`..._FILE`). The value is never in a command, an
  environment or a file that describes the service, and no call returns it.
- **Nothing is started without its secrets**, and a secret in use cannot be forgotten.
- **A crash is never taken for a stop.** Only a service that was stopped through the
  interface is `stopped`.
- **The last success survives** a later failure and a restart of the machine. It is what
  `health: {by: job}` asks for.
- **A missed run at a time of day is made up for** when the machine is back.

These are tests, and the same tests run against both implementations.

### Linux: Docker Compose, systemd and files, without root

Everything belongs to the user Astrocyte runs as, under `~/.local/share/astrocyte`.

- **Services**: one Compose project for each, `aios-<name>`, from a file that is written
  whole each time. It needs Docker Compose 2.21 or later. Every value is escaped, because
  Compose reads a `$` as a variable. Logs are limited to 30 MB for each container.
- **Jobs**: a timer and a service of the user's own systemd. The user has to *linger*, or
  the timers end when it signs out: without that a job is refused, with the command that
  fixes it. The record of each run and the output of the latest one are files.
- **Secrets**: files in a folder that only their owner can enter. The files themselves
  are readable for all, since a container reads them as whichever user its image has.
  They are not encrypted on the disk: that is the disk's job.

### In memory, for tests

`MemoryPlatform` starts nothing. A function says how each command would have gone, so what
uses the interface can be tested with a service that crashes or a job that fails.

### Nothing else starts a program

Ruff refuses `subprocess`, `os.system` and their like, and the Docker packages, everywhere
in `src/` but in `platform/linux.py`. It runs in CI with the other rules.

### A machine that only joins

Such a machine does not run Astrocyte, so it needs no implementation, and any system will
do. It offers three things, each of which its entries already describe:

| It offers | For | In the entry |
|---|---|---|
| **An address** the front door can reach | being opened | `machines.<name>.address` |
| **A sign of life**: a page that answers, or the time of a job's last success | being watched | `health: {by: page}` or `{by: job}` |
| **A way to push its backup**: a connection it opens itself, with a credential of its own that can add and not delete | being backed up | `backup` |

Astrocyte never signs in to it. How a backup is pushed and how a job's success is told are
decided with the backups (v0.5).

### What macOS and Windows would need

Noted, not built:

| | macOS | Windows |
|---|---|---|
| **Services** | Compose, with a Docker that runs in a virtual machine and has to be started itself | The same, in WSL 2 |
| **Jobs** | launchd. A user's agents need the user signed in; without that it takes a daemon, and root to install it. A time missed while the machine was off is not made up for, so the implementation has to | Task Scheduler. It makes up for a missed run if asked to; running with nobody signed in needs a right or a password |
| **Secrets** | Files, as here, or the Keychain, which may stop to ask the person at the screen | Files with an access list: there are no file modes |
| **In the way** | Access to other volumes and network shares is granted by a person, for each program | Paths, line ends, and `/bin/sh` is not there |

What a service cannot have there is the machine's own network or its devices. Home
Assistant uses both (#45). A workload can ask for the network, and an implementation that
does not have it refuses (`shares_its_network`).

## Consequences

### Positive Consequences

- What uses the platform can be tested without one.
- Agents get a small set of calls, none of which deletes data or reads a secret.
- The lessons of the reference deployment are tests now, not comments.

### Negative Consequences

- A Compose feature that the description lacks has to be added to it first.
- The interface is blocking. An API request that applies a service has to do it in a
  thread.
- The containers this runs are apart from the ones in `deploy/coach/compose.yaml`, until
  those move (#45).

### Risks and Mitigations

- **Risk**: the implementation in memory drifts from the real one, and tests pass that
  should not.
- **Mitigation**: both run the same tests. The `platform` job runs them against Docker and
  systemd on every merge request, and fails if they skip.

- **Risk**: a container without a check counts as well while it only runs.
- **Mitigation**: the catalog's applications have health pages, and an entry's health is
  judged by those (ADR-018).

- **Risk**: whoever may use Docker is as good as root on that machine.
- **Mitigation**: the API's container does not get Docker's socket. What acts through this
  interface runs as the user, outside a container.

## Alternatives Considered

### Docker's API instead of its command line

**Pros**: typed answers; no text to read.
**Cons**: Compose is not in it. Networks, start order and "change only what is different"
would be ours to build.
**Why Not Chosen**: Compose does all three, and its file can be read by a person.

### Podman with Quadlet

**Pros**: no daemon, no root; services and jobs both in systemd.
**Cons**: Linux only, and ADR-001 chose Docker.
**Why Not Chosen**: it would be a second implementation, not a better first one.

### Jobs in Astrocyte's own process

**Pros**: the same on every system, no units to write.
**Cons**: no job runs while Astrocyte is down, and a backup most needs to.
**Why Not Chosen**: every system has a scheduler that outlives us.

### Docker's or systemd's own secrets

**Pros**: made for it; systemd can encrypt them.
**Cons**: Docker's need Swarm. Compose's are plain files too, and get no SELinux label.
systemd's reach jobs and not containers.
**Why Not Chosen**: one way for both is easier to keep right.

### A test that searches the source for `docker` and `systemctl`

**Pros**: nothing to configure.
**Cons**: finds words, in comments too, and not what starts a program.
**Why Not Chosen**: Ruff resolves the import, however it is written.

## Related Decisions

- ADR-001: Base Platform (Docker Compose on Debian: the first implementation)
- ADR-014: Agent Actuation Safety Policy (what an agent may do with this)
- ADR-016: Direction (one place that touches the platform; machines that join)
- ADR-018, ADR-019: Service entries and the catalog, which say what to run
