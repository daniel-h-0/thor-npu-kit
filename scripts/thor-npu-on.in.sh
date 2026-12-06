#!/system/bin/sh
# Experimental activation. The packed script writes a module, boot markers and a report. A crash can restart the device and lose unsaved work.
# It leaves boot partitions alone. Use the packed build only.
[ "$(id -u)" = 0 ] || { echo "Run this from the Thor's settings: Run script as Root"; exit 1; }
mkdir /dev/thor-npu-on 2>/dev/null || exit 1   # (a second tap while the first one is still at work; /dev is empty again after a restart)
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

@PREFLIGHT@
[ -n "$out" ] || stop "cannot create a report"
[ "$(getprop sys.boot_completed)" = 1 ] || stop "Android is still starting"
boot=$(cut -c1-8 /proc/sys/kernel/random/boot_id)
[ "${#boot}" = 8 ] || stop "cannot read the boot ID"
case "$boot" in *[!0-9a-f]*) stop "invalid boot ID" ;; esac
# Android's start-up writes "1" to the NPU loader's start switch once (init.qti.kernel.rc, on early-boot) and waits about a minute for that switch to appear
# (61 s on the Thor tested). The loader only appears once the NPU does: switched on inside that minute, that write would start the NPU a second time,
# without recovery on. So wait until it has given up, and in any case until two minutes after the start
i=0; while pgrep -f '[b]oot_cdsp/boot' > /dev/null 2>&1 && [ $i -lt 120 ]; do sleep 1; i=$((i + 1)); done
pgrep -f '[b]oot_cdsp/boot' > /dev/null 2>&1 && stop "Android is still starting the NPU's loader: run this again in two minutes"
up=$(cut -d. -f1 /proc/uptime); [ "$up" -ge 120 ] 2>/dev/null || sleep $((120 - up))
preflight >/dev/null
case "$result" in
  running) say "ON: the NPU was on already"; exit 0 ;;
  eligible|offline) q=$remote ;;
  *) stop "$reason" ;;
esac
[ "$(cut -d. -f1 /proc/uptime)" -ge 120 ] || stop "cannot verify startup delay"
pgrep -f '[b]oot_cdsp/boot' >/dev/null 2>&1
[ "$?" = 1 ] || stop "cannot confirm the loader has finished"
umask 077; mkdir -p $H || stop "no room for its notes"

# The last start was in another boot, and nobody asked for the restart in between: the Thor may have crashed with the NPU on. Say so once; a second run goes on
last=$(cat $H/started 2>/dev/null)
if [ -n "$last" ] && [ "$last" != "$boot" ]; then
  case "$(getprop sys.boot.reason)" in
  *userrequested*|*,shell*) rm -f $H/started ;;
  *) if [ "$(cat $H/warned 2>/dev/null)" != "$boot" ]; then
       echo "$boot" > "$H/warned" || stop "cannot record the warning"
       stop "unexpected restart after the previous attempt. Save this report and investigate before retrying"
     fi ;;
  esac
fi

if [ -z "$q" ]; then
  sed -n '/^#KO /s/^#KO //p' "$0" | base64 -d > $H/thor_npu.ko 2>/dev/null
  [ "$(sha256sum $H/thor_npu.ko | cut -c1-64)" = "@SHA@" ] || stop "this file is incomplete: download it again"
fi

# Abort before each risky operation if its precautions cannot be verified.
dump=/sys/module/qcom_dload_mode/parameters/download_mode
previous=$(cat "$dump") || stop "cannot read crash-dump mode"
case "$previous" in 0|1|Y|N) ;; *) stop "unknown crash-dump mode" ;; esac
restore_dump() {
  [ "$previous" = 1 ] || [ "$previous" = Y ] || return 0
  echo 1 > "$dump" && [ "$(cat "$dump")" = "$previous" ] || say "Warning: could not restore crash-dump mode"
}
echo "$boot" > "$H/started.new" && mv "$H/started.new" "$H/started" && sync &&
  [ "$(cat "$H/started")" = "$boot" ] || stop "cannot persist the boot marker"
echo 0 > "$dump" || stop "cannot disable crash-dump mode"
case "$(cat "$dump")" in 0|N) ;; *) restore_dump; stop "cannot verify crash-dump mode" ;; esac
if [ -z "$q" ]; then
  if ! log=$(insmod "$H/thor_npu.ko" 2>&1); then
    restore_dump
    stop "module load failed: $log"
  fi
  i=0; while [ -z "$(cdsp)" ] && [ $i -lt 10 ]; do sleep 1; i=$((i + 1)); done
  q=$(cdsp)
  [ -n "$q" ] || { restore_dump; stop "module loaded but no cDSP appeared. Restart before retrying"; }
fi

case "$(cat "$q/state")" in
  running) say "ON: the NPU was on already"; exit 0 ;;
  offline) ;;
  *) stop "unexpected processor state. No start requested" ;;
esac
echo enabled > "$q/recovery" && [ "$(cat "$q/recovery")" = enabled ] || { restore_dump; stop "cannot enable processor recovery"; }
[ "$(cat "$q/state")" = offline ] || stop "processor state changed. No start requested"
echo start > "$q/state" || stop "processor start request failed"
i=0; while [ "$(cat $q/state)" != running ] && [ $i -lt 10 ]; do sleep 1; i=$((i + 1)); done
[ "$(cat $q/state)" = running ] || stop "the NPU's processor did not start ($(cat $q/state))"
say "ON: the NPU is on until the next restart."
say "Not tested: whether this unit's NPU calculates correctly everywhere (these chips are sold as having a partly good NPU)."
exit 0
