# ADR-017: Sign-in — Authelia Beside the Front Door

## Status

Accepted. Not built yet; this record fixes the design the implementation
follows.

## Context

The front door ([ADR-015](ADR-015-ingress-and-tls.md)) admits a client by its
**address**: the local network and the tailnet get in, everyone else gets 403.
That says where a request comes from, not who sent it. Two kinds of page follow
from that:

- pages with a login of their own, so a person signs in to each one separately;
- pages with none (the portal, dashboards, small viewers), open to anyone the
  address check lets in.

[ADR-005](ADR-005-zero-trust-networking.md) decided on single sign-on in April
2026 and named Authentik and Keycloak as providers. It pointed at a separate
decision to select one, which was never written. This is that decision.

The same question stands behind the Ops Agent: a policy that says *who* may
approve a change ([ADR-014](ADR-014-actuation-safety-policy.md), #12) needs
somewhere that knows who is asking.

Constraints from the reference deployment:

- it must run on the always-on node, a Raspberry Pi 5 with other work to do;
- it must work with no internet connection;
- its configuration must be files a deployment can keep under version control;
- it must not be able to lock the owner out.

## Decision

Run **[Authelia](https://www.authelia.com/)** on the node that runs the front
door, beside Caddy, as the one sign-in for the deployment.

### Two ways in, chosen per service

| A service that… | Uses | Example |
|-----------------|------|---------|
| supports OpenID Connect | Authelia as its provider | Grafana, GitLab, Open WebUI, Immich |
| has no login | Caddy's `forward_auth`: no request reaches it without a session | the portal, static viewers |
| has its own login and no supported OpenID Connect | **nothing**: it keeps its own | Home Assistant, Jellyfin |

Which one applies is part of the service's entry ([ADR-016](ADR-016-direction-and-graduation.md)),
so the front door and Authelia are configured from the same place. An entry that
says nothing is refused by validation: "no sign-in" has to be written down.

Third-party add-ons that give an application OpenID Connect it does not support
itself are not used by default. They sit in the login path of the thing they
extend and break with its releases.

### What sign-in never guards

- **The equipment the network runs on**: firewall, switch and access point
  controllers, power systems. They are needed most when sign-in is down.
- **Interfaces that programs call.** A model runtime's API, webhooks and the
  like have no person to sign in. They keep tokens, or stay off the front door.

### It must not lock the owner out

- Every service that uses sign-in **keeps a local administrator** that works
  without it. This is tested with Authelia stopped, not assumed.
- Pages with no login of their own **fail closed**: Authelia down means they are
  unreachable through the front door, not open.
- A service with a front door of its own must not depend on this node to admit
  its administrator.
- Turning sign-in off for the deployment is one documented setting.

### Accounts and second factors

- People and groups are a file the deployment supplies, like the portal's
  content. This repository ships an example with no real person in it.
- A second factor is required for administrators. Passkeys and hardware keys
  (WebAuthn) are preferred to codes.
- At least **two** hardware keys are enrolled before sign-in guards anything,
  one of them kept somewhere else.

### Roles

Authelia's groups map to the roles of the policy engine (ADR-014): `viewer`,
`operator`, `admin`. The API and the web UI learn who is asking from the
session. Programs and MCP clients keep bearer tokens, each tied to a role, and
never an administrator's. A person approves; a token does not.

### State

Sessions and enrolled devices live in a small database on the node. It is in the
backup set from the first day, and a restore of it is part of the acceptance
test. Secrets are read from files, never from this repository's configuration.

### Before it is switched on

1. Service entries drive the front door (#15, #16).
2. The node's disk is durable: the reference deployment moves from an SD card to
   an NVMe drive (#51), since sign-in adds to what one failed card would take
   down.
3. Two hardware keys exist.

## Consequences

### Positive Consequences

- One sign-in for a person, and one place to remove someone.
- Pages with no login get one without being changed.
- The policy engine gains a real answer to "who is asking".
- A new service is born with its sign-in decided.

### Negative Consequences

- One more component in the path of most pages, on a node that already carries
  the front door.
- Applications that do not support OpenID Connect still have their own login.
  It is one sign-in for *most* pages, and the documentation says so.

### Risks and Mitigations

- **Risk**: the node fails and takes sign-in with it.
- **Mitigation**: the front door is on the same node, so the pages are already
  down; local administrators and the network equipment do not depend on it.

- **Risk**: a wrong rule opens a page.
- **Mitigation**: validation refuses an entry with no sign-in decision, and the
  end-to-end test asks for each page as a stranger.

## Alternatives Considered

### Pocket ID

**Pros**: very simple; passkeys only.
**Cons**: guards only what speaks OpenID Connect, so pages with no login need a
Caddy plugin or a further proxy; its version 3, a redesign, was a week old when
this was written.
**Why Not Chosen**: the pages with no login are half of the problem.

### Authentik or Keycloak

**Pros**: complete identity platforms, with user self-service, LDAP and SAML.
**Cons**: built for organizations; heavier to run and to keep up to date than a
household on a small node needs.
**Why Not Chosen**: more than is needed. A deployment that already has one can
use it for the OpenID Connect half.

### The tailnet as the identity (tsidp)

**Pros**: no login at all for a device on the tailnet.
**Cons**: its own documentation calls it experimental; it ties sign-in to one
vendor's tailnet, which ADR-005 now leaves open; a device is not a person.
**Why Not Chosen**: not ready, and the wrong dependency.

### Leave it as it is

**Pros**: nothing to run.
**Cons**: every new service adds a login or an open page.
**Why Not Chosen**: it was right for a handful of pages. It does not last.

## Related Decisions

- ADR-005: Zero-Trust Networking (amended: this is its Phase 2)
- ADR-014: Agent Actuation Safety Policy (roles and approvals)
- ADR-015: Ingress and TLS (the front door this stands beside)
- ADR-016: Direction (service entries; what graduates and what starts here)

## Notes

To confirm when it is built: the arm64 image, memory use on the reference node,
and passkey sign-in from the phones and computers in use.
