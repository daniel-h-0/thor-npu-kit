#!/system/bin/sh
# Thor NPU on: switches this AYN Thor's NPU on until the next restart.
#
# TRIED ON ONE THOR ONLY (2026-12-05, with its NPU switched off by the boot chain as on any Thor). Do not hand this out before step 4 of the test plan
# in docs/FINDINGS.md.
#
# Nothing is written to any boot partition. It loads a small module into the running kernel (module/thor_npu.c) and starts the
# NPU's processor. If anything goes wrong, the worst case is that the Thor restarts, and after a restart it is as it was.
# Put it into the Download folder and run it from the Thor's settings: Run script as Root. It writes what happened to thor-npu-on.txt beside this file.
[ "$(id -u)" = 0 ] || { echo "Run this from the Thor's settings: Run script as Root"; exit 1; }
mkdir /dev/thor-npu-on 2>/dev/null || exit 0   # (a second tap while the first one is still at work; /dev is empty again after a restart)
trap 'rmdir /dev/thor-npu-on' EXIT
H=/data/local/thor-npu            # its own folder: the module, and a note of the last start
here=$(cd "$(dirname "$0")" && pwd); out=""
for d in "$here" /data/media/0/Download /sdcard/Download; do
  if ( : > "$d/thor-npu-on.txt" ) 2>/dev/null; then out="$d/thor-npu-on.txt"; break; fi
done
# AYN's root service makes its files readable by root alone: make the report an ordinary file of its folder, which the Files app can open
[ -n "$out" ] && { chmod 664 "$out"; chown "$(stat -c %u:%g "$(dirname "$out")")" "$out"; } 2>/dev/null
say() { echo "$*"; [ -n "$out" ] && echo "$*" >> "$out"; }
stop() { say "NOT ON: $*"; exit 1; }
cdsp() { for q in /sys/class/remoteproc/remoteproc*; do case "$(cat $q/name 2>/dev/null)" in 32300000.*) echo $q ;; esac; done | head -n 1; }

[ "$(getprop ro.product.model)" = "AYN Thor" ] || stop "this is not an AYN Thor"
case "$(uname -r)" in 5.15.*android13-8*) ;; *) stop "this firmware's kernel ($(uname -r)) is not the one this is made for" ;; esac
[ "$(getenforce)" = Enforcing ] && stop "\"Force SELinux\" is on in the Thor's settings. Switch it off there and run this again"
[ "$(getprop sys.boot_completed)" = 1 ] || stop "Android is still starting"
boot=$(cut -c1-8 /proc/sys/kernel/random/boot_id)
q=$(cdsp)
[ -n "$q" ] && [ "$(cat $q/state)" = running ] && { say "ON: the NPU was on already"; exit 0; }
# Android's start-up writes "1" to the NPU loader's start switch once (init.qti.kernel.rc, on early-boot) and waits about a minute for that switch to appear
# (61 s on the Thor tested). The loader only appears once the NPU does: switched on inside that minute, that write would start the NPU a second time,
# without recovery on. So wait until it has given up, and in any case until two minutes after the start
i=0; while pgrep -f '[b]oot_cdsp/boot' > /dev/null 2>&1 && [ $i -lt 120 ]; do sleep 1; i=$((i + 1)); done
pgrep -f '[b]oot_cdsp/boot' > /dev/null 2>&1 && stop "Android is still starting the NPU's loader: run this again in two minutes"
up=$(cut -d. -f1 /proc/uptime); [ "$up" -ge 120 ] 2>/dev/null || sleep $((120 - up))
umask 077; mkdir -p $H || stop "no room for its notes"
q=$(cdsp)

# The last start was in another boot, and nobody asked for the restart in between: the Thor may have crashed with the NPU on. Say so once; a second run goes on
last=$(cat $H/started 2>/dev/null)
if [ -n "$last" ] && [ "$last" != "$boot" ]; then
  case "$(getprop sys.boot.reason)" in
  *userrequested*|*,shell*) rm -f $H/started ;;
  *) if [ "$(cat $H/warned 2>/dev/null)" != "$boot" ]; then
       echo $boot > $H/warned
       stop "the Thor restarted by itself after the NPU was last switched on. If you want to try all the same, run this once more"
     fi ;;
  esac
fi

if [ -z "$q" ]; then
  sed -n '/^#KO /s/^#KO //p' "$0" | base64 -d > $H/thor_npu.ko 2>/dev/null
  [ "$(sha256sum $H/thor_npu.ko | cut -c1-64)" = "@SHA@" ] || stop "this file is incomplete: download it again"
fi

# From here on a fault restarts the Thor: the note of this attempt is on storage first, and the restart is a plain one (no crash-dump mode, which would
# wait for the power button). Loading the module already counts, because Qualcomm's driver takes the new device at once
echo $boot > $H/started; sync
echo 0 > /sys/module/qcom_dload_mode/parameters/download_mode 2>/dev/null
if [ -z "$q" ]; then
  insmod $H/thor_npu.ko 2>&1 | while read l; do say "$l"; done
  i=0; while [ -z "$(cdsp)" ] && [ $i -lt 10 ]; do sleep 1; i=$((i + 1)); done
  q=$(cdsp)
  [ -n "$q" ] || stop "the kernel did not take it: $(dmesg 2>/dev/null | grep thor_npu | tail -n 2 | sed 's/^.*thor_npu: //' | tr '\012' ' ')"
fi

# The start itself. A refused start makes this kernel restart the Thor (the note above covers it). With recovery on, a start that only times out does not
echo enabled > $q/recovery
echo start > $q/state; rc=$?
i=0; while [ "$(cat $q/state)" != running ] && [ $i -lt 10 ]; do sleep 1; i=$((i + 1)); done
[ "$(cat $q/state)" = running ] || stop "the NPU's processor did not start (code $rc, $(cat $q/state))"
say "ON: the NPU is on until the next restart."
say "Not tested: whether this unit's NPU calculates correctly everywhere (these chips are sold as having a partly good NPU)."
exit 0
