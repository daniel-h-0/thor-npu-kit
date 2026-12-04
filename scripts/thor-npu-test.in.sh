#!/system/bin/sh
# Thor NPU test: can this AYN Thor's NPU do frame generation, and is any part of it faulty?
#
# The NPU has to be on (thor-npu-on.sh). Run it from the Thor's settings: Run script as Root. It takes about a minute.
# Put your own Lossless.dll (from Lossless Scaling) beside this file to see frame generation itself: a frame the NPU made, between two
# real ones, is saved as thor-npu-test.png. The report is thor-npu-test.txt, also beside this file.
# It changes nothing: its program runs from a folder of its own, which is removed at the end. It sends nothing anywhere.
# The frame generation engine in it is github.com/daniel-h-0/lsfg-hexagon (GPL-3.0-or-later).
[ "$(id -u)" = 0 ] || { echo "Run this from the Thor's settings: Run script as Root"; exit 1; }
# AYN's root service reads one line of a script's output and then closes the pipe, which ends a script that prints more: so the work runs on its own
[ -t 1 ] || [ "$1" = run ] || { setsid sh "$0" run < /dev/null > /dev/null 2>&1 & exit 0; }
mkdir /dev/thor-npu-test 2>/dev/null || exit 0   # (a second tap while the first one is still at work; /dev is empty again after a restart)
trap 'rmdir /dev/thor-npu-test' EXIT
D=/data/local/tmp/thor-npu-test
here=$(dirname "$0"); to=""
for d in "$here" /sdcard/Download /data/media/0/Download; do
  if ( : > "$d/thor-npu-test.txt" ) 2>/dev/null; then to=$d; break; fi
done
say() { echo "$*"; [ -n "$to" ] && echo "$*" >> "$to/thor-npu-test.txt"; }
val() { tr -d '\000' < "$1" 2>/dev/null; }

say "Thor NPU test 1 (it takes about a minute; the answer is at the end)"
say "$(getprop ro.product.model), $(getprop ro.build.display.id), chip $(val /sys/devices/soc0/machine) (id $(val /sys/devices/soc0/soc_id))"
on=no
for q in /sys/class/remoteproc/remoteproc*; do case "$(val $q/name)" in 32300000.*|*cdsp*) [ "$(val $q/state)" = running ] && on=yes ;; esac; done
[ $on = yes ] || { say "ANSWER: the NPU is off. Switch it on first (thor-npu-on.sh), then run this again."; exit 1; }

dll=-
for f in "$here/Lossless.dll" /sdcard/Download/Lossless.dll /data/media/0/Download/Lossless.dll; do [ -f "$f" ] && { dll=$f; break; }; done

umask 022; rm -rf $D; mkdir -p $D || { say "ANSWER: not tested: no room for the test's program"; exit 1; }
trap 'rm -rf $D; rmdir /dev/thor-npu-test' EXIT
sed -n '/^#BIN /s/^#BIN //p' "$0" | base64 -d 2>/dev/null | gzip -dc 2>/dev/null | tar -x -C $D 2>/dev/null
[ "$(cat $D/thor-npu-test $D/libthorflow_skel.so 2>/dev/null | sha256sum | cut -c1-64)" = "@SHA@" ] || { say "ANSWER: not tested: this file is incomplete, download it again"; exit 1; }
[ "$dll" = - ] || { cp "$dll" $D/Lossless.dll && dll=$D/Lossless.dll; }
chmod 755 $D/thor-npu-test

export LD_LIBRARY_PATH=/vendor/lib64:/system/lib64
export ADSP_LIBRARY_PATH="$D;/vendor/dsp/cdsp;/vendor/lib/rfsa/adsp;/dsp"
cd $D
./thor-npu-test $D "$dll" $D/picture.png 2>&1 | while IFS= read -r l; do say "$l"; done
if [ -f $D/picture.png ] && [ -n "$to" ] && cp $D/picture.png "$to/thor-npu-test.png"; then say "  (the picture is thor-npu-test.png, beside this report)"; fi
exit 0
