#!/usr/bin/env bash
# check-plan.py must refuse each bad plan and pass the good one.
set -euo pipefail
cd "$(dirname "$0")/.."
# A refusal is a non-zero exit WITHOUT a traceback: a crash must not count as
# rejecting a bad plan. Capture the output rather than pipe it into grep -- under
# pipefail a crashed writer's status would mask grep's match.
run() {
  local out rc=0
  out="$(python3 scripts/check-plan.py "$@" 2>&1)" || rc=$?
  case "$out" in
    *Traceback*) echo "check-plan.py crashed on: $*" >&2; echo "$out" >&2; exit 1 ;;
  esac
  return "$rc"
}
run tests/plans/safe.txt
run --allow-replace tests/plans/replace.txt
for bad in replace destroy volume incomplete; do
  if run "tests/plans/$bad.txt"; then echo "accepted $bad.txt" >&2; exit 1; fi
done
# No plan to read is a usage error, not a traceback (run exits on a traceback).
if run; then echo "accepted no plan" >&2; exit 1; fi
echo "check-plan: ok"
