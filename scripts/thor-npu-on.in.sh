#!/system/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Thor NPU on: switches this AYN Thor's NPU on until the next restart. Run only the packed file (dist/), from Thor settings > Run script as Root.
# It loads a small module into the running kernel and starts the NPU. Boot partitions are not touched; the module and a note of each start stay in
# /data/local/thor-npu. A refused start restarts the Thor, so save first.
[ "$(id -u)" = 0 ] || { echo "Run this from the Thor's settings: Run script as Root"; exit 1; }
@IDENTITY@
# (not an AYN Thor or Odin2 Portal: nothing is written, not even the lock or a report; the check says what it finds)
is_thor "$(prop ro.product.manufacturer)" "$(prop ro.product.model)" || { echo "NOT ON: this is not an AYN Thor or Odin2 Portal: nothing was done"; exit 1; }
mkdir /dev/thor-npu-on 2>/dev/null || exit 1   # (a second tap while the first one is still at work; /dev is empty again after a restart)
trap 'rmdir /dev/thor-npu-on' EXIT
H=/data/local/thor-npu            # its own folder: the module, and a note of the last start
@FRESH@
here=$(cd "$(dirname "$0")" && pwd); out=""
for d in "$here" /data/media/0/Download /sdcard/Download; do
  fresh 3 "$d" thor-npu-on.txt && { out="$d/thor-npu-on.txt"; break; }
done
say() { echo "$*"; [ -n "$out" ] && echo "$*" >&3; }
stop() { say "NOT ON: $*"; exit 1; }
cdsp() { for q in /sys/class/remoteproc/remoteproc*; do case "$(cat $q/name 2>/dev/null)" in 32300000.*) echo $q ;; esac; done | head -n 1; }

@PREFLIGHT@
@LOADER@
[ -n "$out" ] || stop "cannot create a report"
[ "$(getprop sys.boot_completed)" = 1 ] || stop "Android is still starting"
boot=$(cut -c1-8 /proc/sys/kernel/random/boot_id)
[ "${#boot}" = 8 ] || stop "cannot read the boot ID"
case "$boot" in *[!0-9a-f]*) stop "invalid boot ID" ;; esac
# Android's start-up writes "1" to the NPU loader's start switch once (init.qti.kernel.rc, on early-boot) and waits about a minute for that switch to appear
# (61 s on the Thor tested). The loader only appears once the NPU does: switched on inside that minute, that write would start the NPU a second time,
# without recovery on. Manual callers always wait two minutes. The automatic job already waited in the app, where it can be cancelled.
if ! automatic_dir "$here"; then
  i=0; while pgrep -f '[b]oot_cdsp/boot' > /dev/null 2>&1 && [ $i -lt 120 ]; do sleep 1; i=$((i + 1)); done
  pgrep -f '[b]oot_cdsp/boot' > /dev/null 2>&1 && stop "Android is still starting the NPU's loader: run this again in two minutes"
  up=$(cut -d. -f1 /proc/uptime); [ "$up" -ge 120 ] 2>/dev/null || sleep $((120 - up))
fi
preflight >/dev/null
case "$result" in
  running) say "ON: the NPU was on already"; exit 0 ;;
  eligible|offline) q=$remote ;;
  *) stop "$reason" ;;
esac
up=$(cut -d. -f1 /proc/uptime)
if ! [ "$up" -ge 120 ] 2>/dev/null; then
  automatic_dir "$here" && [ "$up" -ge 75 ] 2>/dev/null && [ "$result" = eligible ] && writer_finished || stop "cannot verify startup delay"
fi
pgrep -f '[b]oot_cdsp/boot' >/dev/null 2>&1
[ "$?" = 1 ] || stop "cannot confirm the loader has finished"
umask 077; mkdir -p $H || stop "no room for its notes"

# The last start was in another boot, and nobody asked for the restart in between: the Thor may have crashed with the NPU on. Say so once; a second run goes on
last=$(cat $H/started 2>/dev/null)
if [ -n "$last" ] && [ "$last" != "$boot" ]; then
  # (on the Thor tested, the power menu's restart reads reboot,userrequested and adb reboot reads reboot,shell; every crash read plain reboot)
  case "$(getprop sys.boot.reason)" in
  *userrequested*|*,shell*) rm -f $H/started ;;
  *) if [ "$(cat $H/warned 2>/dev/null)" != "$boot" ]; then
       echo "$boot" > "$H/warned" || stop "cannot record the warning"
       stop "the Thor restarted by itself after the NPU was last switched on. To try all the same, run this once more"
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
  if [ -z "$q" ]; then
    restore_dump
    why=$(dmesg 2>/dev/null | grep thor_npu | tail -n 2 | sed 's/^.*thor_npu: //' | tr '\012' ' ')
    stop "the kernel did not take it: ${why}(restart before trying again)"
  fi
fi

case "$(cat "$q/state")" in
  running) say "ON: the NPU was on already"; exit 0 ;;
  offline) ;;
  *) stop "the NPU is in an unexpected state ($(cat "$q/state")): nothing was started" ;;
esac
echo enabled > "$q/recovery" && [ "$(cat "$q/recovery")" = enabled ] || { restore_dump; stop "cannot enable processor recovery"; }
[ "$(cat "$q/state")" = offline ] || stop "the NPU's state changed meanwhile: nothing was started"
echo start > "$q/state" || stop "the NPU's processor refused the start"
i=0; while [ "$(cat $q/state)" != running ] && [ $i -lt 10 ]; do sleep 1; i=$((i + 1)); done
[ "$(cat $q/state)" = running ] || stop "the NPU's processor did not start ($(cat $q/state))"
say "ON: the NPU is on until the next restart."
say "Not tested: whether this unit's NPU calculates accurately (run Self-test to check both the vector and tensor units)."
exit 0
