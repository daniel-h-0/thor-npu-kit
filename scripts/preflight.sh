val() { [ -r "$1" ] && tr '\000' ' ' < "$1" | tr '\012' ' ' | sed 's/ *$//'; }
soc() { val /sys/devices/soc0/$1; }
# kcrc <function>: the checksum the vendor's own kernel modules carry for it (a 64-byte entry of their __versions section: the checksum, four zero bytes,
# the name, zeros), or nothing
kcrc() {
  for m in $(grep -l -a "$1" /vendor_dlkm/lib/modules/*.ko /vendor/lib/modules/*.ko 2>/dev/null); do
    for k in $(grep -a -b -o "$1" "$m" | cut -d: -f1); do
      [ "$k" -ge 8 ] || continue
      w=$(od -A n -t x4 -j $((k - 8)) -N 8 "$m" | tr -s ' ' | sed 's/^ //')
      [ "${w#* }" = 00000000 ] && [ "${w%% *}" != 00000000 ] || continue
      [ "$(od -A n -t x1 -j $((k + ${#1})) -N 1 "$m" | tr -d ' ')" = 00 ] || continue
      echo "${w%% *}"; return
    done
  done
}

# Shared by the check and the activation script. The processor state is independent of the device tree.
preflight() {
  node=; compat=; dt=; processor=absent; remote=; ambiguous=no
  for n in /proc/device-tree/soc/*cdsp*@32300000 /proc/device-tree/soc/*npu*@32300000; do
    [ -d "$n" ] || continue
    s=$(val $n/status); echo "NPU entry: $(basename $n), $(val $n/compatible), status ${s:-none}"
    [ -z "$node" ] || ambiguous=yes
    node=$(basename "$n"); dt=$s; compat=$(val "$n/compatible")
  done
  for q in /sys/class/remoteproc/remoteproc*; do
    [ -d "$q" ] || continue
    name=$(val "$q/name"); state=$(val "$q/state")
    echo "processor: $name is $state, firmware $(val "$q/firmware")"
    case "$name" in 32300000.*)
      [ -z "$remote" ] || ambiguous=yes
      remote=$q; processor=${state:-unknown} ;;
    esac
  done
  echo "cDSP state: $processor"
  fw=missing; for f in /vendor/firmware_mnt/image/cdsp.mdt /vendor/firmware/cdsp.mdt; do [ -f $f ] && fw=$f; done
  echo "NPU firmware: $fw"
  echo "NPU temperature sensors: $(grep -l -s nspss /sys/class/thermal/thermal_zone*/type | wc -l | tr -d ' ')"
  need="of_find_node_opts_by_path of_find_property of_platform_device_create _printk"; miss=""
  for s in $need; do grep -q " __ksymtab_$s\$" /proc/kallsyms || miss="$miss $s"; done
  echo "kernel functions the unlock calls: ${miss:+missing:}${miss:-all there}"
  # The kernel loads a module only if the checksums it carries for the kernel's interface are this kernel's. The vendor's own modules carry this kernel's:
  # compare them with the unlock's (module/thor_npu.c)
  fits=yes; differ=""
  for e in module_layout:0222dd63 _printk:92997ed8 of_find_node_opts_by_path:160c9308 of_find_property:ba82ac8f of_platform_device_create:9b0800fe; do
    c=$(kcrc ${e%%:*})
    if [ -z "$c" ]; then [ $fits = yes ] && fits=unknown; differ="$differ ${e%%:*} (not found)"
    elif [ "$c" != "${e#*:}" ]; then fits=no; differ="$differ ${e%%:*} ($c, the unlock's ${e#*:})"; fi
  done
  echo "the unlock's module fits this kernel: $fits${differ:+:$differ}"
  # Keep the contiguous loader pattern out of the sh -c command line searched by pgrep.
  ld="not attached"
  for device in /sys/bus/platform/drivers/cdsp-loader/*cdsp-loader*; do
    [ -e "$device" ] && ld=attached
  done
  loader=/sys/kernel/boot_cdsp
  echo "NPU loader: $ld, start switch $([ -e "$loader/boot" ] && echo present || echo absent)"
  case "$(val /proc/sys/kernel/modules_disabled)" in 0) modules=yes ;; 1) modules=no ;; *) modules=unknown ;; esac
  echo "modules may be loaded: $modules"
  maker=$(prop ro.product.manufacturer); model=$(prop ro.product.model); kernel=$(uname -r); security=$(getenforce 2>/dev/null)
  decide
}

decide() {
  result=blocked
  # (first: off supported AYN handhelds nothing below matters, a running NPU included)
  if ! is_thor "$maker" "$model"; then result=not-thor; reason="this is not an AYN Thor or Odin2 Portal (${maker:-no maker}, ${model:-no model}): the kit changes nothing here"
  elif [ "$ambiguous" = yes ]; then result=unknown; reason="more than one NPU entry or processor was found: this needs a look first"
  elif [ "$processor" = running ]; then result=running; reason="this Thor's NPU is on already"
  elif [ -z "$node" ]; then reason="no NPU entry was found: the unlock cannot work here"
  elif [ "$compat" != qcom,kalama-cdsp-pas ]; then reason="the NPU entry is not the one the unlock is made for"
  elif [ "$security" = Enforcing ]; then reason="Force SELinux is on in Thor settings: the unlock needs it off"
  elif [ "$security" != Permissive ]; then result=unknown; reason="the SELinux mode could not be read"
  elif [ "$fw" = missing ]; then reason="the NPU's firmware is not on this Thor"
  else
    case "$kernel" in 5.15.*android13-8|5.15.*android13-8-*) ;; *) reason="this firmware's kernel is not the one the unlock is made for (5.15, android13-8)"; return ;; esac
    case "$processor" in
      offline)
        case "$dt" in ok|okay) result=offline; reason="the NPU is there but stopped: it can be started" ;;
          *) result=unknown; reason="the NPU is stopped and its entry is not as expected: this needs a look first" ;; esac ;;
      absent)
        if [ "$node" != remoteproc-cdsp@32300000 ] || [ "$dt" != no ]; then result=unknown; reason="the NPU entry is not as expected: this needs a look first"
        elif [ "$modules" = no ]; then reason="this kernel loads no modules"
        elif [ "$modules" != yes ]; then result=unknown; reason="whether this kernel loads modules could not be read"
        elif [ -n "$miss" ]; then reason="the kernel lacks what the unlock needs"
        elif [ "$fits" = no ]; then reason="this firmware's kernel interface is not the one the unlock was built for (it would need a new build)"
        elif [ "$fits" != yes ]; then result=unknown; reason="whether the unlock fits this firmware could not be read: this needs a look first"
        else result=eligible; reason="this Thor has a switched-off NPU, and the unlock is made for exactly this"
        fi ;;
      *) result=unknown; reason="the NPU is in an unexpected state ($processor)" ;;
    esac
  fi
}
