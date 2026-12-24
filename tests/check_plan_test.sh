#!/usr/bin/env bash
# check-plan.py must refuse each bad plan and pass the good one.
set -euo pipefail
cd "$(dirname "$0")/.."
# A refusal is exit code 1 with the expected refusal message and WITHOUT a
# traceback: a missing file, interpreter error, or crash must not count as
# rejecting a bad plan. Capture the output rather than pipe it into grep --
# under pipefail a crashed writer's status would mask grep's match.
run_ok() {
  local out rc=0
  out="$(python3 scripts/check-plan.py "$@" 2>&1)" || rc=$?
  case "$out" in
    *Traceback*) echo "check-plan.py crashed on: $*" >&2; echo "$out" >&2; exit 1 ;;
  esac
  if [ "$rc" -ne 0 ]; then
    echo "expected success (rc=0) on $*, got rc=$rc" >&2
    echo "$out" >&2
    exit 1
  fi
}

expect_refuse() {
  local expect="$1"; shift
  local out rc=0
  out="$(python3 scripts/check-plan.py "$@" 2>&1)" || rc=$?
  case "$out" in
    *Traceback*) echo "check-plan.py crashed on: $*" >&2; echo "$out" >&2; exit 1 ;;
  esac
  if [ "$rc" -ne 1 ]; then
    echo "expected refusal (rc=1) on $*, got rc=$rc" >&2
    echo "$out" >&2
    exit 1
  fi
  case "$out" in
    *"$expect"*) ;;
    *)
      echo "expected refusal message containing '$expect' on $*, got:" >&2
      echo "$out" >&2
      exit 1 ;;
  esac
}

for f in safe replace destroy volume incomplete; do
  [ -f "tests/plans/$f.txt" ] || { echo "missing fixture tests/plans/$f.txt" >&2; exit 1; }
done

run_ok tests/plans/safe.txt
run_ok --allow-replace tests/plans/replace.txt
for bad in replace destroy volume; do
  expect_refuse "would be lost" "tests/plans/$bad.txt"
done
expect_refuse "no plan summary found" tests/plans/incomplete.txt
# No plan to read is a usage error, not a traceback.
expect_refuse "usage: check-plan.py"
echo "check-plan: ok"
