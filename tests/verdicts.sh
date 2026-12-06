#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cc -Wall -Wextra -Werror -Iselftest selftest/main.c tests/verdicts.c -o "$tmp/test"
check() {
  wanted=$1; text=$2; shift 2
  rc=0
  env "$@" "$tmp/test" "$tmp" fixture.dll > "$tmp/report" || rc=$?
  [ "$rc" = "$wanted" ] && grep -Fq "$text" "$tmp/report" || { cat "$tmp/report"; exit 1; }
}
check 0 'WORKS for the test scene'
check 2 'incomplete coverage' PARTIAL=1
check 1 'mismatches detected' PARTIAL=1 BAD=1
check 2 'Frame generation: incomplete' TIMEOUT=1
check 2 'Frame generation: incomplete' CRASH=1
"$tmp/test" "$tmp" > "$tmp/report"
grep -Fq 'add Lossless.dll' "$tmp/report"
echo 'Native verdicts passed'
