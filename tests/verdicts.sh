#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cc -Wall -Wextra -Werror -Iselftest selftest/main.c tests/verdicts.c -o "$tmp/test"
check() {
  wanted=$1; text=$2; shift 2
  rc=0
  env "$@" "$tmp/test" "$tmp" fixture.dll > "$tmp/report" || rc=$?
  [ "$rc" = "$wanted" ] && grep -Fq "$text" "$tmp/report" || { echo "wanted exit $wanted and '$text', got $rc:"; cat "$tmp/report"; exit 1; }
}
check 0 'Frame generation: WORKS on this NPU'
check 0 'no fault found in the tensor unit'
# the tensor unit never decides the exit code: frame generation is what the kit is for
check 0 'AI models:        only partly tested' PARTIAL=1
check 0 'a fault in the tensor unit' PARTIAL=1 BAD=1
check 2 'Frame generation: not fully tested' TIMEOUT=1
check 2 'Frame generation: not fully tested' CRASH=1
"$tmp/test" "$tmp" > "$tmp/report"
grep -Fq 'add your Lossless.dll' "$tmp/report"
# a run of the tensor test alone answers with its own result
rc=0; BAD=1 "$tmp/test" "$tmp" - - tensor > "$tmp/report" || rc=$?
[ "$rc" = 1 ] || { echo "tensor alone with a fault: exit $rc"; exit 1; }
echo 'Native verdicts passed'
