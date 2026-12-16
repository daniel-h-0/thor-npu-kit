# Inlined in status and Switch on. Only the private automatic job may use the shorter delay.
automatic_dir() {
  case "$1" in /data/user/0/*/files/boot-run|/data/data/*/files/boot-run) return 0 ;; *) return 1 ;; esac
}

# The vendor's one-shot writer waits for the loader switch, then exits 1 if it never appeared.
# Require one exact timeout in this boot's kernel ring. A missing process alone proves nothing.
# Keep the command split so pgrep never sees the searched string in our own sh -c argument.
writer_finished() (
  [ "$(getprop ro.product.model)" = "AYN Thor" ] && [ "$(getprop ro.build.display.id)" = Thor_V1.0.0.377_20260206_165408_user ] || return 1
  loader=/sys/kernel/boot_cdsp
  [ "$(getprop sys.boot_completed)" = 1 ] && [ ! -e "$loader/boot" ] || return 1
  case "$(getprop sys.boot.reason)" in reboot,shell|reboot,userrequested|shutdown,userrequested) ;; *) return 1 ;; esac
  pgrep -f '[b]oot_cdsp/boot' >/dev/null 2>&1
  [ "$?" = 1 ] || return 1
  # Five measured timeouts at 65.23-65.49 s, after 60.65-60.78 s. Drop all other log content.
  writer="/vendor/bin/init[.]qti[.]write[.]sh /sys/kernel/[b]oot_cdsp/boot 1"
  event="^\[ *6[0-9][.][0-9]{5,6}\] init: Service 'exec [0-9]+ \($writer\)' \(pid [1-9][0-9]*\)"
  timeout="exited with status 1 oneshot service took 60[.][0-9]{6} seconds in background$"
  evidence=$(
    { dmesg 2>/dev/null && echo READ_OK; } |
      grep -E '^READ_OK$|[b]oot_cdsp/boot .*exited with status' |
      sed -E "s|$event $timeout|timeout|" | tr '\n' ':'
  )
  [ "$evidence" = 'timeout:READ_OK:' ]
)
