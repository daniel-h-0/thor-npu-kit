#!/system/bin/sh
# Thor NPU test: can this AYN Thor's NPU do frame generation, and is any part of it faulty?
#
# The NPU has to be on (thor-npu-on.sh). Put it into the Download folder and run it from the Thor's settings: Run script as Root. It takes about
# a minute.
# Put your own Lossless.dll (from Lossless Scaling) beside this file to see frame generation itself: a frame the NPU made, between two
# real ones, is saved as thor-npu-test.png. The report is thor-npu-test.txt, also beside this file.
# It writes a report and optional picture. Temporary files are removed on normal exit. Nothing is uploaded.
# The frame generation engine in it is github.com/daniel-h-0/lsfg-hexagon (GPL-3.0-or-later).
[ "$(id -u)" = 0 ] || { echo "Run this from the Thor's settings: Run script as Root"; exit 1; }
@IDENTITY@
# (not an AYN Thor: nothing is written or loaded, not even the lock or a report)
is_thor "$(prop ro.product.manufacturer)" "$(prop ro.product.model)" || { echo "ANSWER: not tested: this is not an AYN Thor: nothing was done"; exit 1; }
mkdir /dev/thor-npu-test 2>/dev/null || exit 1   # (a second tap while the first one is still at work; /dev is empty again after a restart)
trap 'rmdir /dev/thor-npu-test' EXIT
here=$(cd "$(dirname "$0")" && pwd); to=""
for d in "$here" /data/media/0/Download /sdcard/Download; do
  if ( : > "$d/thor-npu-test.txt" ) 2>/dev/null; then to=$d; break; fi
done
# AYN's root service makes its files readable by root alone: make what it writes ordinary files of their folder, which the Files app can open
mine() { chmod 664 "$1"; chown "$(stat -c %u:%g "$(dirname "$1")")" "$1"; } 2>/dev/null
[ -n "$to" ] && mine "$to/thor-npu-test.txt"
say() { echo "$*"; [ -n "$to" ] && echo "$*" >> "$to/thor-npu-test.txt"; }
val() { tr -d '\000' < "$1" 2>/dev/null; }

say "Thor NPU test 4 (it takes about a minute; the answer is at the end)"
say "$(getprop ro.product.model), $(getprop ro.build.display.id), chip $(val /sys/devices/soc0/machine) (id $(val /sys/devices/soc0/soc_id))"
on=no
for q in /sys/class/remoteproc/remoteproc*; do case "$(val $q/name)" in 32300000.*) [ "$(val $q/state)" = running ] && on=yes ;; esac; done
[ $on = yes ] || { say "ANSWER: the NPU is off. Switch it on first (thor-npu-on.sh), then run this again."; exit 1; }

# Lossless.dll beside this file only (from the menu, that is the Download folder): a file anywhere else is never read as root
dll=-; [ -f "$here/Lossless.dll" ] && dll=$here/Lossless.dll

fail() { say "ANSWER: not tested: $*"; exit 2; }
[ -n "$to" ] || fail "cannot create the report"
umask 077
D=$(mktemp -d /data/local/thor-npu-test.XXXXXXXX) || fail "cannot create a private test folder"
trap 'rm -rf "$D"; rmdir /dev/thor-npu-test' EXIT
sed -n '/^#BIN /s/^#BIN //p' "$0" | base64 -d > "$D/payload.gz" 2>/dev/null || fail "invalid payload"
s=$(sha256sum "$D/payload.gz" | cut -c1-64)
[ "$s" = "@SHA@" ] || fail "payload checksum mismatch. Download a fresh copy"
gzip -dc "$D/payload.gz" > "$D/payload.tar" || fail "cannot decompress the test"
tar -xf "$D/payload.tar" -C "$D" thor-npu-test libthorflow_skel.so || fail "cannot extract the test"
if [ "$dll" != - ]; then
  cp "$dll" "$D/Lossless.dll" || fail "cannot copy Lossless.dll"
  dll=$D/Lossless.dll
fi
chmod 755 "$D/thor-npu-test" || fail "cannot prepare the executable"

export LD_LIBRARY_PATH=/vendor/lib64:/system/lib64
export ADSP_LIBRARY_PATH="$D;/vendor/dsp/cdsp;/vendor/lib/rfsa/adsp;/dsp"
cd "$D" || fail "cannot enter the test folder"
# POSIX pipelines return the last command's status. Keep the program's status while streaming its output.
{ ./thor-npu-test "$D" "$dll" "$D/picture.png"; echo "$?" > "$D/exit"; } 2>&1 | while IFS= read -r l; do say "$l"; done
rc=$(cat "$D/exit") || fail "missing program exit status"
case "$rc" in 0|1|2) ;; *) fail "test process ended unexpectedly (exit $rc)" ;; esac
if [ -f $D/picture.png ] && [ -n "$to" ] && cp $D/picture.png "$to/thor-npu-test.png"; then
  mine "$to/thor-npu-test.png"; say "  (the picture is thor-npu-test.png, beside this report)"
fi
exit "$rc"
