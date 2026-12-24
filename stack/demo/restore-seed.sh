#!/usr/bin/env bash
# Seeds the demo tier's read-only service data from the tape's demo/ subtree
# (#9): quarry pool, curated export, precomputed EvalReports, curator's
# live-mode corpus (#14), and atlas jobs plus the DEMs they were built
# from. Runs BEFORE `compose up` -- unlike core's
# restore-tape.sh, which loads INTO running stores -- because these are
# bind-mount SOURCES the containers read at start. Idempotent via a marker.
# Same archive as scripts/build-tape.sh; only demo/ is used here (core reads
# lineage/qdrant/blobs, which this ignores).
set -euo pipefail
# Capture an operator-supplied override BEFORE sourcing: a plain assignment in
# a sourced file overwrites the environment (set -a only marks for export), so
# deploy.env's baked TAPE_DUMP_URL would otherwise clobber the fresh URL
# passed on the command line.
CLI_TAPE_URL="${TAPE_DUMP_URL:-}"
set -a
# shellcheck source=/dev/null
. /opt/argus/deploy.env
set +a

MARKER=/srv/argus/.seed-restored
# Set while a forced re-seed is replacing data; records the tape URL so a
# resumed run finishes with the same tape instead of falling back to deploy.env.
RESEED=/srv/argus/.seed-reseed-pending
PENDING_URL=""
if [ -f "$RESEED" ]; then
  SEED_FORCE=1
  IFS= read -r PENDING_URL < "$RESEED" || true
fi

# deploy.env carries the URL the host was born with -- useless once an R2
# presign has expired. An operator-supplied TAPE_DUMP_URL (captured above)
# takes precedence, then any URL recorded when an earlier forced re-seed was
# interrupted, before falling back to deploy.env:
#   TAPE_DUMP_URL='<fresh url>' /opt/argus/stack/restore-seed.sh
TAPE_URL="${CLI_TAPE_URL:-${PENDING_URL:-${TAPE_DUMP_URL:-}}}"

# SEED_FORCE=1 replaces an existing seed: whatever the new tape lacks is removed.
[ -f "$MARKER" ] && [ "${SEED_FORCE:-}" != 1 ] && { echo "demo seed already restored"; exit 0; }
# "Empty" is degraded, not broken -- except quarry: its pool is mounted
# :ro, so unlike the pre-0.2.3 rw mount it cannot create a store on first
# request, and /ready plus every data GET answer 503 until a pool is
# seeded. The other tiers render empty pages.
[ -z "$TAPE_URL" ] && { echo "no tape_dump_url set, demo tiers start empty (quarry 503s until seeded -- its :ro mount forbids creating a store)"; exit 0; }

cd /srv/argus
# Mirror restore-tape.sh's fetch: separate transport failures from an expired
# presign so the message names the actual fix. See docs/runbook.md.
rm -f tape.tar.zst
curl_rc=0
http_code="$(curl -sSL --retry 3 --retry-all-errors --retry-delay 5 \
  --remove-on-error -o tape.tar.zst -w '%{http_code}' "$TAPE_URL")" || curl_rc=$?
if [ "$curl_rc" -ne 0 ]; then
  rm -f tape.tar.zst
  echo "could not fetch the tape: curl exited $curl_rc -- transport (DNS/TLS/dropped)," >&2
  echo "not the URL. Retry before rebuilding the tape." >&2
  exit 1
fi
case "$http_code" in
  2??) ;;
  401|403)
    rm -f tape.tar.zst
    echo "the tape URL was rejected (HTTP $http_code) -- an R2 presign expires after" >&2
    echo "7 days. Rebuild with 'make tape', then re-run PASSING the fresh URL (the one" >&2
    echo "in deploy.env expired with it), and set the tape_dump_url workspace variable:" >&2
    echo "  TAPE_DUMP_URL='<new url>' /opt/argus/stack/restore-seed.sh" >&2
    exit 1 ;;
  *)
    rm -f tape.tar.zst
    echo "the tape fetch returned HTTP $http_code -- check what tape_dump_url points at." >&2
    exit 1 ;;
esac

# An older, core-only tape has no demo/ subtree: come up empty (the pre-#9
# behaviour) rather than failing, since that tape is still valid for core.
# List once into a variable and match it in the shell: `... | grep -q` lets
# grep exit on its first match, the writer then dies of SIGPIPE, and pipefail
# reports a present subtree as absent once the listing outgrows a pipe buffer.
# (A here-string is no better: a large one needs a writable temp file.)
members="$(tar --zstd -tf tape.tar.zst)" || { echo "cannot read the tape archive" >&2; exit 1; }
case $'\n'"$members" in
  *$'\n'demo/*) has_demo=1 ;;
  *) has_demo=0 ;;
esac
if [ "$has_demo" = 0 ] && [ "${SEED_FORCE:-}" = 1 ]; then
  # A forced re-seed promises the old seed is replaced. Coming up "empty" here
  # would keep every tier's previous files and mark the restore done, so refuse
  # instead of deleting or keeping anything: the operator picked the wrong tape.
  rm -f tape.tar.zst
  echo "SEED_FORCE=1 but this tape carries no demo/ subtree -- refusing: the current" >&2
  echo "seed stays as it is and is NOT replaced. Pass a #9-aware tape (make tape)." >&2
  exit 1
fi
if [ "$has_demo" = 0 ]; then
  echo "this tape carries no demo/ subtree -- tiers start empty (rebuild with a" >&2
  echo "#9-aware 'make tape' to seed them; quarry 503s until then, its :ro mount" >&2
  echo "forbids creating a store). A later tape that does carry demo/ needs" >&2
  echo "SEED_FORCE=1." >&2
  rm -f tape.tar.zst
  # Without the marker, every argus-update downloads the archive again to
  # learn the same fact.
  touch "$MARKER"
  exit 0
fi
rm -rf /srv/argus/tape && mkdir -p /srv/argus/tape
tar --zstd -xf tape.tar.zst -C /srv/argus/tape demo
if [ "${SEED_FORCE:-}" = 1 ]; then
  (umask 077 && printf '%s\n' "$TAPE_URL" > "$RESEED")
  rm -f "$MARKER"
fi

# Drop each tier's tree onto its mount source. Copy the CONTENTS (-a to keep
# the layout the services expect) so the existing mount point is preserved.
seed() {  # seed <subtree> <dest>
  local sub="/srv/argus/tape/demo/$1" dest="$2"
  # A forced re-seed must not keep the old seed's files: a stale -wal beside a
  # new quarry DB 503s, and dropped jobs or reports would still be listed. Empty
  # the mount source rather than remove it; running containers bind its inode.
  # Only when forced, so data from anywhere but a seed is never deleted.
  if [ "${SEED_FORCE:-}" = 1 ] && [ -d "$dest" ]; then
    find "$dest" -mindepth 1 -delete
  fi
  [ -d "$sub" ] || { echo "  (no $1 in tape; $dest left empty)"; return 0; }
  mkdir -p "$dest"
  cp -a "$sub/." "$dest/"
  # The tape preserves whatever owners and modes the build box had (tapes
  # older than the pack-time normalization in build-tape.sh carry them
  # verbatim), and these trees are read through :ro mounts by images that
  # may not run as root -- quarry 0.2.3+ is uid 10001 (argus-quarry#8) --
  # so grant world-read (a+rX: read plus directory traversal) per tier,
  # or every GET 500s on open(). Per seed, not after the loop, so a
  # failure in a later tier cannot strand this one seeded-but-unreadable.
  chmod -R a+rX "$dest"
  echo "  seeded $dest ($(find "$sub" -type f | wc -l | tr -d ' ') files)"
}
seed samples /srv/argus/samples
seed quarry  /srv/argus/quarry
seed exports /srv/argus/exports
seed proof   /srv/argus/proof
seed atlas   /srv/argus/atlas
seed dem     /srv/argus/dem
# apply.sh made these before the seed ran, and a forced re-seed empties proof/.
mkdir -p /srv/argus/proof/reports /srv/argus/proof/exports /srv/argus/proof/runs

rm -rf /srv/argus/tape tape.tar.zst
touch "$MARKER"
rm -f "$RESEED"
echo "demo seed restored"
