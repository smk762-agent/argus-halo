#!/usr/bin/env bash
# check-plan.py must refuse each bad plan and pass the good one.
set -euo pipefail
cd "$(dirname "$0")/.."
run() { python3 scripts/check-plan.py "$@" >/dev/null 2>&1; }
run tests/plans/safe.txt
run --allow-replace tests/plans/replace.txt
for bad in replace destroy volume incomplete; do
  if run "tests/plans/$bad.txt"; then echo "accepted $bad.txt" >&2; exit 1; fi
done
# No plan to read is a usage error, not a traceback.
if python3 scripts/check-plan.py 2>&1 | grep -q Traceback; then echo "crashed without a plan" >&2; exit 1; fi
if run; then echo "accepted no plan" >&2; exit 1; fi
echo "check-plan: ok"
