#!/usr/bin/env bash
# Bring the demo tier to the state this stack checkout describes. Run by
# /opt/argus/argus-update after every fetch (first boot included), so it must
# be idempotent: mkdirs are -p, the seed restore is marker-gated, and
# `compose up -d` only touches services whose definition changed.
set -euo pipefail
cd "$(dirname "$0")"

set -a
# shellcheck source=/dev/null
. /opt/argus/.env
# shellcheck source=/dev/null
. /opt/argus/deploy.env
set +a

# Create every mount source before compose starts. Docker would create a
# missing bind source as a root-owned directory anyway, but doing it here keeps
# the seed layout explicit and matches what the tape restores into (#9).
mkdir -p /srv/argus/samples /srv/argus/quarry /srv/argus/exports \
  /srv/argus/proof/reports /srv/argus/proof/exports /srv/argus/proof/runs \
  /srv/argus/atlas /srv/argus/dem

# Install the Caddyfile at a fixed path OUTSIDE the swapped stack tree,
# truncating in place: the running container's bind mount pins the inode it
# resolved at creation, so writing through the same inode (core's
# prometheus.yml render does the same) is what lets the reload below actually
# see a merged route edit. Mounting the in-tree copy would go stale on every
# argus-update swap -- the mv replaces the directory entry, not the inode.
# Remember a content change before the write. The container bind-mounts this
# inode, so compose up does not reload it; a later branch does, and only then.
# The marker outlives a failed run: the retry finds the file already written.
caddy_pending=/opt/argus/.caddy-reload-pending
if ! cmp -s Caddyfile /opt/argus/Caddyfile; then
  touch "$caddy_pending"
fi
cat Caddyfile > /opt/argus/Caddyfile

# The CSP report sink's code, installed the same way and for the same reason.
# Its container only reads the file at start, so a change needs a restart,
# which `compose up` does not do for a bind-mounted file (below).
sink_pending=/opt/argus/.csp-sink-restart-pending
if ! cmp -s csp-reports/csp_sink.py /opt/argus/csp_sink.py; then
  touch "$sink_pending"
  cat csp-reports/csp_sink.py > /opt/argus/csp_sink.py
fi

# Seed the read-only mount sources BEFORE the containers that mount them start
# (#9). A no-op when tape_dump_url is unset or the tape predates the demo/
# subtree -- though an unseeded quarry answers 503 on /ready and its data
# routes until a pool arrives: its :ro mount forbids creating a store. The
# other tiers render empty pages. A genuine seed FAILURE (e.g. an expired
# presign) is degraded, not fatal: it must not wedge the deploy itself, or a
# stale tape URL blocks every future pin/route update before `compose up`.
./restore-seed.sh \
  || echo "restore-seed.sh failed -- demo tiers stay empty; see the error above and docs/runbook.md (Seed the tape)" >&2

# The sourced env above also feeds compose's ${VAR} interpolation (DOMAIN and
# the mount targets); each service lists the keys it gets.
# -p pins the project name: compose derives it from the compose-file directory
# otherwise, and this file used to live in /opt/argus ("argus") but now lives
# in /opt/argus/stack -- an unpinned name would orphan every container and
# named volume (caddy_data and the origin cert!) on the first in-place update.
docker compose -p argus -f compose.yaml up -d --remove-orphans
if [ -f "$sink_pending" ]; then
  docker compose -p argus -f compose.yaml restart csp-reports
  rm -f "$sink_pending"
fi

# A Caddyfile edit does not recreate the caddy container (the file is a bind
# mount), so reload explicitly when the file changed. Zero-downtime.
# Retried: on first boot the admin socket can lag the container's `running`
# state by a moment. A reload still failing after that is a real error -- the
# running config would silently stay stale -- so it fails the apply, with
# caddy's stderr kept visible instead of discarded.
# A caddy that is not running is also a failed apply. Skipping the reload
# used to exit 0 while the file on disk and the process (or its absence)
# disagreed.
if ! docker compose -p argus -f compose.yaml ps caddy --status running -q 2>/dev/null | grep -q .; then
  echo "caddy is not running after compose up -- the Caddyfile was not reloaded" >&2
  exit 1
fi
if [ -f "$caddy_pending" ]; then
  reloaded=""
  for _ in 1 2 3; do
    if docker compose -p argus -f compose.yaml exec -T caddy \
      caddy reload --config /etc/caddy/Caddyfile; then
      reloaded=1
      break
    fi
    sleep 2
  done
  [ -n "$reloaded" ] || {
    echo "caddy reload FAILED -- the running config is stale; see caddy's error above" >&2
    exit 1
  }
  rm -f "$caddy_pending"
fi
