#!/system/bin/sh
# demo.sh <app uid>: how the app starts its live demos' helper (thor-npu-demo serve, beside this file; demo/serve.c). Like the self-test, the
# helper runs from a private copy (a root-only folder under /data/local, removed when it ends): itself, the engine's DSP library, the networks,
# Qualcomm's QNN runtime when the app carries it (found there first, by the linker and by the DSP) and the user's Lossless.dll if chosen. QNN's
# V73 skel is a file beside this one; its three ARM libraries are the app's native libraries, in the folder qnn.dir names (the app writes it,
# and it must be an installed app's lib/arm64 under /data/app, which no app can write). It waits 15 seconds for the app to connect to demo.sock
# in this folder, serves that one connection and ends with it. What it prints is appended to demo.log (a file the app made, so it may read it);
# its last line is "##EXIT <code>".
# This prints one line and returns at once (the root service reads one line). Off a supported AYN handheld it does nothing (app\build.ps1 pastes in
# the scripts' identity check, scripts/identity.sh).
@IDENTITY@
is_thor "$(prop ro.product.manufacturer)" "$(prop ro.product.model)" || { echo "demo.sh: not an AYN Thor or Odin2 Portal: nothing was done"; exit 1; }
cd "${0%/*}" || { echo "demo.sh: no folder"; exit 1; }
case "$1" in '' | *[!0-9]*) echo "demo.sh: no uid"; exit 1 ;; esac
pidof thor-npu-demo > /dev/null && { echo "busy demo"; exit 1; }
for d in on test; do [ -d "/dev/thor-npu-$d" ] && { echo "busy $d"; exit 1; }; done
rm -rf /data/local/thor-npu-demo.*   # (a copy left by a helper that was stopped hard; none runs now)
for f in thor-npu-demo libthorflow_skel.so demo.log; do [ -f "$f" ] || { echo "demo.sh: no $f"; exit 1; }; done
L=
if [ -f qnn.dir ]; then
  L=$(head -n 1 qnn.dir)
  case "$L" in /data/app/*/lib/arm64) ;; *) echo "demo.sh: qnn.dir names no app library folder"; exit 1 ;; esac
  case "$L" in *..* | *[!A-Za-z0-9/._=~+-]*) echo "demo.sh: qnn.dir names no app library folder"; exit 1 ;; esac
  for f in libQnnHtp.so libQnnHtpPrepare.so libQnnHtpV73Stub.so; do [ -f "$L/$f" ] || { echo "demo.sh: no $f in the app's libraries"; exit 1; }; done
  [ -f libQnnHtpV73Skel.so ] || { echo "demo.sh: no libQnnHtpV73Skel.so"; exit 1; }
fi
umask 077
D=$(mktemp -d /data/local/thor-npu-demo.XXXXXXXX) || { echo "demo.sh: no private folder"; exit 1; }
if ! cp thor-npu-demo libthorflow_skel.so ./*.net "$D/" || ! chmod 700 "$D/thor-npu-demo"; then rm -rf "$D"; echo "demo.sh: cannot copy"; exit 1; fi
if [ -n "$L" ] && ! cp "$L/libQnnHtp.so" "$L/libQnnHtpPrepare.so" "$L/libQnnHtpV73Stub.so" libQnnHtpV73Skel.so "$D/"; then
  rm -rf "$D"; echo "demo.sh: cannot copy"; exit 1
fi
[ -f Lossless.dll ] && cp Lossless.dll "$D/Lossless.dll"
setsid sh -c 'cd "$1" && LD_LIBRARY_PATH="$1:/vendor/lib64:/system/lib64" ADSP_LIBRARY_PATH="$1;/vendor/dsp/cdsp;/vendor/lib/rfsa/adsp;/dsp" ./thor-npu-demo serve "$2" "$3"; echo "##EXIT $?"; cd / && rm -rf "$1"' \
  demo "$D" "$1" "$PWD" < /dev/null >> "$PWD/demo.log" 2>&1 &
echo "started demo"
