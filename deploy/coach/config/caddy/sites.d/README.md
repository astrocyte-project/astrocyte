# Sites a deployment adds to the front door

Every `*.caddy` file in this directory is imported into the front door's `route`
block, after the client guard. The front door publishes the portal by itself and
nothing else: every other page, Grafana and Home Assistant included, comes from here.

**Render them from the service entries** rather than writing them:
`aios services render front-door` (see `docs/service-entries.md`). What an entry cannot
say goes in a file of its own beside the rendered one. It holds a host matcher and what
answers it:

```caddyfile
@unifi host unifi.{$ASTROCYTE_PROXY_DOMAIN}
reverse_proxy @unifi https://127.0.0.1:8443 {
	transport http {
		tls_insecure_skip_verify
	}
}
```

The name is covered by the wildcard certificate, so a new site needs no DNS or
certificate work. A site here is reachable by every client the guard lets in:
think before publishing something that was management-only.

This directory ships empty, so a new node publishes its portal alone. A deployment
keeps its files with its own configuration and points `ASTROCYTE_PROXY_SITES` at them
rather than editing this checkout (see `.env.example`).
