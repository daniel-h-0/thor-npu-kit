# fresh <fd> <folder> <name>: opens descriptor <fd> on a new, empty <folder>/<name> made here, an ordinary file of the folder's owner (AYN's
# root service makes its files readable by root alone; the Files app can then open it). Whatever had the name goes first (a link: the link
# itself), and the file is made only where nothing is then (noclobber), so a link put at that name in a folder others can write is never
# followed. The file is written, and its mode and owner set, only through the descriptor, never by name again. 1: not made.
fresh() {
  [ -d "$2" ] || return 1
  rm -f "$2/$3" 2>/dev/null
  set -C; { eval "command exec $1>\"\$2/\$3\""; } 2>/dev/null; set +C
  [ -f "/proc/$$/fd/$1" ] || { eval "exec $1>&-"; return 1; }
  { chmod 664 "/proc/$$/fd/$1"; chown "$(stat -c %u:%g "$2")" "/proc/$$/fd/$1"; } 2>/dev/null
  return 0
}
