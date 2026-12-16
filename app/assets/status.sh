#!/system/bin/sh
# status.sh: what the app's first screen shows. It only reads. Written into status.txt beside it (a file the app made, so it may read it), one
# key=value a line; it prints one line.
cd "${0%/*}" || { echo "status.sh: no folder"; exit 1; }
v() { tr -d '\000' < "$1" 2>/dev/null | tr '\012' ' ' | sed 's/ *$//'; }
@LOADER@
{
  echo "uid=$(id -u)"
  echo "context=$(v /proc/self/attr/current)"
  echo "selinux=$(getenforce 2>/dev/null)"
  echo "model=$(getprop ro.product.model)"
  echo "firmware=$(getprop ro.build.display.id)"
  echo "kernel=$(uname -r)"
  echo "boot=$(cut -c1-8 /proc/sys/kernel/random/boot_id)"
  up=$(cut -d. -f1 /proc/uptime)
  echo "uptime=$up"
  if automatic_dir "$PWD" && [ "$up" -ge 70 ] && [ "$up" -lt 120 ] && writer_finished; then
    echo "writer_finished=1"
  fi
  echo "boot_reason=$(getprop sys.boot.reason)"
  for n in /proc/device-tree/soc/*cdsp*@32300000 /proc/device-tree/soc/*npu*@32300000; do
    [ -d "$n" ] && echo "npu_entry=$(basename "$n") $(v "$n/status")"
  done
  for q in /sys/class/remoteproc/remoteproc*; do
    case "$(v "$q/name")" in 32300000.*) echo "npu_processor=$(v "$q/state")" ;; esac
  done
  [ -d /sys/module/thor_npu ] && echo "module=loaded" || echo "module=absent"
  echo "last_switch_on=$(cat /data/local/thor-npu/started 2>/dev/null)"
  # the switch-on script's and the self-test's own locks: held while one runs, and until the next restart if one was killed
  for d in on test; do [ -d "/dev/thor-npu-$d" ] && echo "busy_$d=1"; done
  # the live demos' helper (demo.sh): it holds the NPU while it runs
  pidof thor-npu-demo > /dev/null && echo "busy_demo=1"
  echo "end=1"
} > "$PWD/status.txt" 2>/dev/null
echo "status ok"
