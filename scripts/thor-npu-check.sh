#!/system/bin/sh
# Thor NPU check: is there a switched-off NPU on this AYN Thor, and could it be switched on?
#
# It only READS. It changes nothing, starts nothing, installs nothing, and sends nothing anywhere.
# Run it from the Thor's own settings: Settings > Thor settings > Run script as Root, then pick this file.
# The answer is in thor-npu-check.txt beside this file (else in the Download folder). It holds the model, the firmware's and the
# kernel's version and the chip's type. No serial number, account, address or file name of yours is in it.
VERSION=1
here=$(dirname "$0"); out=""
for d in "$here" /sdcard/Download /data/media/0/Download /data/local/tmp; do
  if ( : > "$d/thor-npu-check.txt" ) 2>/dev/null; then out="$d/thor-npu-check.txt"; break; fi
done
prop() { getprop "$1"; }
val() { [ -r "$1" ] && tr '\000' ' ' < "$1" | tr '\012' ' ' | sed 's/ *$//'; }
soc() { val /sys/devices/soc0/$1; }

report() {
  echo "Thor NPU check $VERSION"
  echo "model: $(prop ro.product.model) ($(prop ro.product.manufacturer)), Android $(prop ro.build.version.release)"
  echo "firmware: $(prop ro.build.display.id)"
  echo "vendor: $(prop ro.vendor.build.fingerprint)"
  echo "kernel: $(uname -r)"
  echo "started as: $(id -u), $(val /proc/self/attr/current); SELinux $(getenforce 2>/dev/null)"
  echo "bootloader: $(prop ro.boot.vbmeta.device_state), $(prop ro.boot.verifiedbootstate); slot $(prop ro.boot.slot_suffix)"
  echo "chip: $(soc machine), id $(soc soc_id), revision $(soc revision), $(soc sku)"
  echo "chip's partly good blocks: nsp $(soc nsp), subset_parts $(soc subset_parts)"

  state=none
  for n in /proc/device-tree/soc/*cdsp*@32300000 /proc/device-tree/soc/*npu*@32300000; do
    [ -d "$n" ] || continue
    s=$(val $n/status); echo "NPU entry: $(basename $n), $(val $n/compatible), status ${s:-none}"
    case "$(basename $n)-$s" in remoteproc-cdsp@32300000-no) [ $state = none ] && state=off ;; *-ok|*-okay) state=on ;; esac
  done
  for q in /sys/class/remoteproc/remoteproc*; do [ -d $q ] && echo "processor: $(val $q/name) is $(val $q/state), firmware $(val $q/firmware)"; done
  fw=missing; for f in /vendor/firmware_mnt/image/cdsp.mdt /vendor/firmware/cdsp.mdt; do [ -f $f ] && fw=$f; done
  echo "NPU firmware: $fw"
  echo "NPU temperature sensors: $(grep -l -s nspss /sys/class/thermal/thermal_zone*/type | wc -l | tr -d ' ')"
  need="of_find_node_opts_by_path of_find_property of_platform_device_create _printk"; miss=""
  for s in $need; do grep -q " __ksymtab_$s\$" /proc/kallsyms || miss="$miss $s"; done
  echo "kernel functions the unlock calls: ${miss:+missing:}${miss:-all there}"
  echo "modules may be loaded: $([ "$(val /proc/sys/kernel/modules_disabled)" = 0 ] && echo yes || echo no)"
  echo ""

  no=""
  [ "$(prop ro.product.model)" = "AYN Thor" ] || no="$no this is not an AYN Thor;"
  case "$(uname -r)" in 5.15.*android13-8*) ;; *) no="$no the kernel is not the one the unlock is made for (5.15, android13-8);" ;; esac
  [ "$fw" = missing ] && no="$no the NPU's firmware is not on this device;"
  [ -n "$miss" ] && no="$no the kernel lacks what the unlock needs;"
  if [ $state = on ]; then echo "ANSWER: this Thor's NPU is switched on already."
  elif [ $state = none ]; then echo "ANSWER: no NPU entry was found. The unlock cannot work here."
  elif [ -n "$no" ]; then echo "ANSWER: there is a switched-off NPU, but the unlock would refuse:$no"
  else
    echo "ANSWER: this Thor has a switched-off NPU, and the unlock is made for exactly this."
    [ "$(getenforce 2>/dev/null)" = Enforcing ] && echo "(\"Force SELinux\" is on in the Thor's settings. The unlock needs it off.)"
  fi
}
if [ "$(id -u)" != 0 ]; then echo "Run this from the Thor's settings: Run script as Root"; exit 1; fi
report > "${out:-/dev/null}" 2>&1
[ -n "$out" ] && chmod 664 "$out" 2>/dev/null
[ -n "$out" ] && cat "$out" || report
