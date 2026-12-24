# Caddy with the Cloudflare DNS provider module (ADR-015).
#
# Stock Caddy carries no DNS provider modules, and ACME DNS-01 is the only way to
# get a publicly trusted certificate for a name that resolves to a private
# address — which is what a front door on a LAN or tailnet has.
#
# The build stage runs on the build machine's own architecture and cross-compiles,
# so the compile needs no emulation. Only the final stage's package upgrade runs
# on the target architecture: building the arm64 image off an amd64 machine needs
# QEMU for that one short step.
#
# The two Caddy tags below are literal, and must match: Dependabot bumps literal
# tags and cannot follow one passed in as a build argument. (An argument named
# CADDY_VERSION would also be shadowed: the builder image exports its own, with a
# leading "v", and xcaddy would be asked for "vv2.11.9".) xcaddy builds the Caddy
# version of the builder image it runs in.
FROM --platform=$BUILDPLATFORM docker.io/library/caddy:2.11.9-builder AS build
ARG TARGETOS
ARG TARGETARCH
ARG CADDY_DNS_CLOUDFLARE_VERSION=v0.2.4
# Caddy 2.11.9 pins Go libraries that carry HIGH advisories found since. Requiring
# the fixed versions raises them for this build; Go picks the highest version
# anything asks for, so these can never pull a library *down* once Caddy itself
# moves past it. Drop each line when the Caddy tags above carry its fix.
#   golang.org/x/net: CVE-2026-78661 (x/net/html), then CVE-2026-97044 and
#     CVE-2026-97047 (fixed in v0.64.0)
#   github.com/klauspost/compress: CVE-2026-116591 (zstd; fixed in v1.20.2)
# Each is named by a package of its module (xcaddy imports what --with names):
# x/net/html and compress/zstd, both plain libraries with no side effects.
ARG GOLANG_X_NET_VERSION=v0.64.0
ARG KLAUSPOST_COMPRESS_VERSION=v1.20.2
RUN GOOS=${TARGETOS} GOARCH=${TARGETARCH} xcaddy build \
      --with github.com/caddy-dns/cloudflare@${CADDY_DNS_CLOUDFLARE_VERSION} \
      --with golang.org/x/net/html@${GOLANG_X_NET_VERSION} \
      --with github.com/klauspost/compress/zstd@${KLAUSPOST_COMPRESS_VERSION} \
      --output /out/caddy

FROM docker.io/library/caddy:2.11.9 AS runtime
# Alpine security updates the stock image has not picked up yet: it is rebuilt
# less often than its packages are patched, as the API image's base is. The scan
# and the release build this stage without the cache, or the step would keep the
# packages of the day it first ran.
RUN apk upgrade --no-cache
COPY --from=build /out/caddy /usr/bin/caddy
