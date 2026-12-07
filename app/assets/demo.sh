#!/system/bin/sh
# demo.sh <app uid>: how the app starts its live demos' helper (thor-npu-demo serve, beside this file; demo/serve.c). Like the self-test, the
# helper runs from a private copy (a root-only folder under /data/local, removed when it ends): itself, the engine's DSP library, the networks,
# Qualcomm's QNN runtime when the app carries it (found there first, by the linker and by the DSP) and the user's Lossless.dll if chosen. It waits 15 seconds for the app to connect to demo.sock in this folder, serves that one
# connection and ends with it. What it prints is appended to demo.log (a file the app made, so it may read it); its last line is "##EXIT <code>".
# This prints one line and returns at once (the root service reads one line).
cd "${0%/*}" || { echo "demo.sh: no folder"; exit 1; }
case "$1" in '' | *[!0-9]*) echo "demo.sh: no uid"; exit 1 ;; esac
pidof thor-npu-demo > /dev/null && { echo "busy demo"; exit 1; }
for d in on test; do [ -d "/dev/thor-npu-$d" ] && { echo "busy $d"; exit 1; }; done
rm -rf /data/local/thor-npu-demo.*   # (a copy left by a helper that was stopped hard; none runs now)
for f in thor-npu-demo libthorflow_skel.so demo.log; do [ -f "$f" ] || { echo "demo.sh: no $f"; exit 1; }; done
umask 077
D=$(mktemp -d /data/local/thor-npu-demo.XXXXXXXX) || { echo "demo.sh: no private folder"; exit 1; }
if ! cp thor-npu-demo libthorflow_skel.so ./*.net "$D/" || ! chmod 700 "$D/thor-npu-demo"; then rm -rf "$D"; echo "demo.sh: cannot copy"; exit 1; fi
for f in libQnn*.so; do [ -f "$f" ] || continue; cp "$f" "$D/" || { rm -rf "$D"; echo "demo.sh: cannot copy"; exit 1; }; done
[ -f Lossless.dll ] && cp Lossless.dll "$D/Lossless.dll"
setsid sh -c 'cd "$1" && LD_LIBRARY_PATH="$1:/vendor/lib64:/system/lib64" ADSP_LIBRARY_PATH="$1;/vendor/dsp/cdsp;/vendor/lib/rfsa/adsp;/dsp" ./thor-npu-demo serve "$2" "$3"; echo "##EXIT $?"; cd / && rm -rf "$1"' \
  demo "$D" "$1" "$PWD" < /dev/null >> "$PWD/demo.log" 2>&1 &
echo "started demo"
