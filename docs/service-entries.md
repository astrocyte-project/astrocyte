# Service entries

One file describes a deployment: its machines, and one entry for each service it
runs. An entry says where the service is, who can reach it, who signs people in,
which tunnels it opens, what is backed up and how to tell that it is well. The
reasons are in [ADR-018](adr/ADR-018-service-entries.md).

The file belongs to the deployment and stays with its own configuration, never in
this repository. A whole example, with every choice in it, is
[`services.example.yaml`](../deploy/coach/config/services.example.yaml).

> **What reads it today:** the front door and the portal, through
> [`aios services render`](#rendering), and what [starts a service](#running-a-service).
> The sign-in and the backups follow, each in its own issue.

## Checking a file

```bash
aios services check services.yaml   # or set ASTROCYTE_SERVICES_FILE and name nothing
aios services schema                # the JSON Schema, for an editor or another tool
aios services catalog               # the applications an entry can name
```

The check prints one line for each problem and exits with 1 if there is any, or
with 2 if there is no file to read:

```text
services.photos.backup: missing: say what to back up and how, or `by: none` with a reason
services.photos.machine: 'cellar' is not one of `machines`
```

It reads only the file. It does not ask whether a machine or a page answers.

## Rendering

```bash
aios services render front-door services.yaml --output caddy-sites/services.caddy
aios services render portal services.yaml --widgets widgets.yaml --output homepage/services.yaml
```

The first writes the sites Caddy imports (`ASTROCYTE_PROXY_SITES`), the second
Homepage's `services.yaml` (`ASTROCYTE_PORTAL_CONFIG`). Without `--output` the text is
printed. When anything is wrong nothing is written, so the last good file stays.
Rendering changes no running service: reload Caddy afterwards
([runbook](runbooks/coach-node-provisioning.md), §8.7).

- **Each site answers its `reach` only.** Other clients get 403. The front door's own
  client list (`ASTROCYTE_PROXY_ALLOW`) still applies first, so an entry can narrow who
  gets in, never widen it.
- **An entry with `sign_in: {by: front-door}` is closed for now**: its site answers 503,
  and the command says so. The front door cannot sign anyone in yet (#132), and an
  entry that asks for it must not be open in the meantime. To publish such a page today,
  say so: `by: none`, with the reason.
- **A tile shows whether the service is well** when its `health` is a page. Homepage asks
  the service itself from the node, whichever machine it is on. A state or a job is not
  shown yet.
- **Widgets are not in an entry**, because they mean something to Homepage only. They
  stand in a file of their own, by service, as Homepage documents them. A secret in it
  is a `{{HOMEPAGE_VAR_…}}` reference, never the value:

  ```yaml
  grafana:
    type: grafana
    url: http://127.0.0.1:3000
    username: "{{HOMEPAGE_VAR_GRAFANA_USER}}"
    password: "{{HOMEPAGE_VAR_GRAFANA_PASSWORD}}"
  ```

## Running a service

Astrocyte runs the applications [from the catalog](#from-the-catalog): Home Assistant,
Immich, Miniflux, Nextcloud, SilverBullet and Vaultwarden. The reasons are in
[ADR-021](adr/ADR-021-running-an-application.md).

```bash
export ASTROCYTE_SERVICES_FILE=services.yaml ASTROCYTE_MACHINE=node
aios services secret feeds admin   # only if `start` asks for it
aios services start feeds          # start it, or change it to what its entry says now
aios services status               # every service here, or the parts of one: status feeds
aios services logs feeds database  # what one part wrote
aios services stop feeds           # until it is started again
aios services remove feeds         # its data and its secrets stay
```

The entry has to say which `version` to run, in quotes if it is a number. To update an
application, change it and `start` again. **Make a backup first**: Astrocyte does not
yet, and most applications cannot go back.

- **Run it on the machine itself**, as the user the services are to belong to. That
  machine needs Docker with Compose, and the user the right to use it. `ASTROCYTE_MACHINE`
  says which of `machines` it is; a service of another one is refused.
- **It answers where the front door looks for it**: the machine's `address`, or the
  entry's `host`, at `port`. That has to be an IP address. If the machine is known by a
  name, give its IP address as `host`. On an address that others can reach, have the
  machine's firewall let only the front door in.
- **Open Home Assistant, Immich and SilverBullet right after their first start.** They
  belong to whoever sets them up first.
- **Home Assistant** is on the machine's own network, to find devices. It answers at port
  8123 on every address the machine has, so its firewall decides who reaches it past the
  front door. It trusts a front door on the same machine; for one on another machine, add
  that in its own settings, under *Network*.
- **Vaultwarden** takes no sign-ups: invite people on its page `/admin`, which the
  password you gave it opens.
- **Nextcloud and Miniflux** start with an account `admin` and the password you gave.
  Change it there later; giving another one here changes nothing.

### Files of your own

An application can be given files you keep with your entries, such as Home Assistant's
automations:

```yaml
version: 1
domain: home.example.org

networks:
  everywhere: [192.0.2.0/24]

machines:
  node:
    address: 127.0.0.1

services:
  home-assistant:
    app: home-assistant
    version: "2026.12.3"
    machine: node
    address: {by: front-door, name: ha, reach: everywhere}
    sign_in: {by: own}
    files:
      /config/configuration.yaml: home-assistant/configuration.yaml
      /config/packages: home-assistant/packages   # every file in it
```

On the left is where the application looks for it, on the right where it is, beside or
below the entries' file. The application can read it and not change it, so give only what
you want to edit yourself. After a change, `start` the service again. Text only, and no
secrets.

### Its data

Its data is in volumes named `aios-<service>_…`, and Astrocyte never deletes them.

## The smallest file

```yaml
version: 1
domain: home.example.org

networks:
  everywhere: [192.0.2.0/24]

machines:
  node:
    address: 127.0.0.1

services:
  photos:
    name: Photos
    machine: node
    run_by: astrocyte
    address: {by: front-door, name: photos, port: 2283, reach: everywhere}
    sign_in: {by: openid-connect}
    backup:
      by: capture
      data:
        - {what: library, how: files}
        - {what: photos, how: postgres}
    health: {by: page, page: /api/server/ping}
```

| Key | What it is |
|---|---|
| `version` | The format's version: 1 |
| `domain` | The domain the front door serves; each service gets one name under it |
| `networks` | Names for ranges of client addresses, used by `reach` |
| `machines` | The machines, by name. `address` is where **the front door** finds one, so the machine the front door runs on is `127.0.0.1` |
| `groups` | The portal's sections, in their order |
| `services` | The entries, by name. That name is the service's identity: it is what everything else refers to |

## From the catalog

Astrocyte knows a few applications. An entry that names one with `app` says only what the
deployment has to decide:

```yaml
version: 1
domain: home.example.org

networks:
  everywhere: [192.0.2.0/24]

machines:
  node:
    address: 127.0.0.1

groups: [Home]

services:
  passwords:
    app: vaultwarden
    machine: node
    address: {by: front-door, name: passwords, reach: everywhere}
    sign_in: {by: own}
    tile: {group: Home}
```

- **From the catalog when left out:** `name`, `run_by` (`astrocyte`), the address's
  `port`, `backup`, `health`, and the tile's `description` and `icon`.
- **Never from the catalog:** the `version` to run, `machine`, who can `reach` it and `sign_in`. A sign-in that
  the application does not offer is refused.
- **What the entry says counts, a whole part at a time.** An application that keeps its
  data somewhere else needs its own `backup`, with everything in it. Compare the
  catalog's with how yours is set up:
  [`src/astrocyte/registry/catalog/`](../src/astrocyte/registry/catalog/).

`port` is the one the application listens on. If its machine offers it on another, give
that one.

A service the catalog does not know is described in full, as above. The reasons are in
[ADR-019](adr/ADR-019-application-catalog.md).

## An entry

Every part that is a choice says which one with `by`.

| Part | If left out | Choices |
|---|---|---|
| `app` | everything is written out | An application [from the catalog](#from-the-catalog), which then answers for some of the parts below |
| `version` | `start` refuses it | The version of the `app` to [run](#running-a-service) |
| `files` | none | [Files of your own](#files-of-your-own) for the `app` |
| `name` | refused | What a person calls it |
| `machine` | refused | One of `machines` |
| `run_by` | refused | `astrocyte`; `own-tool`, when something else starts and stops it; `nobody`, for a device that is only reached |
| `address` | not published | `front-door` or `own` |
| `sign_in` | **refused** | `openid-connect`, `front-door`, `own`, or `none` with a `reason` |
| `tunnels` | none | A list |
| `backup` | **refused** | `capture`, or `none` with a `reason` |
| `health` | refused | `page`, `state` or `job` |
| `tile` | no tile | How it appears on the portal |

`by: none` has to say why. "No backup" is then a decision somebody can read a
year later, and not something that was forgotten.

### `address`

- **`by: front-door`**: a `name` under the domain, passed on to the machine's
  address at `port`. `scheme` is `http` unless it says `https`; `self_signed: true`
  accepts a certificate no authority signed. `path` is where a person starts, when
  it is not the root. `host` is for a service that answers somewhere other than at
  its machine's address.
- **`by: own`**: a `url` the service serves itself, past the front door.

`reach` names the network whose clients may open it. An address belongs to one
service: two entries with the same name, the same port on one host or the same
`url` are refused. So is `http` on port 443 or `https` on port 80, for which Caddy
would refuse every site.

### `sign_in`

| `by` | Use it when the service… |
|---|---|
| `openid-connect` | supports OpenID Connect |
| `front-door` | has no login. No request reaches it without a session, so it needs an address the front door serves |
| `own` | has its own login and no supported OpenID Connect |
| `none` | is called by programs, or has nothing to open |

[ADR-017](adr/ADR-017-sign-in.md) says what sign-in never guards.

### `tunnels`

A way in or out of the deployment: a `name`, a `direction` (`in` or `out`), `who`
uses it, where it goes `to`, and how to `close` it. Tunnels are recorded for now:
nothing opens, measures or stops one because of its entry.

### `backup`

`data` lists each piece of data with `what` it is (a volume, a folder, a database)
and `how` a consistent copy is taken:

| `how` | The copy is |
|---|---|
| `files` | the files as they are, for data that is not written to while it is read |
| `postgres`, `mysql`, `sqlite`, `mongodb` | a dump or copy made by the database's own means |
| `export` | what the application's own backup or export makes |

### `health`

- **`by: page`**: a path on the service's address, or a whole address.
- **`by: state`**: the platform says it runs. `part` names the piece to ask about
  when it is not named as the entry is. A service `run_by: nobody` has no state.
- **`by: job`**: a `job` whose last success is at most `within_hours` old.

### `tile`

The `group` it is in, a `description` of at most 80 characters and an `icon`. A
service with no address of its own can give a `link` to open instead.

## Secrets

An entry holds none. No key takes one, and an address with a user name or password
in it is refused.
