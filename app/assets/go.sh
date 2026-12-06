#!/system/bin/sh
# go.sh <check|on|test>: how the app starts one of the unlock's files (thor-npu-<step>.sh, the very file the menu runs, beside this one). It runs that
# file's script (its "#: " lines) as one script, as the menu's launcher line does, with the file's path as $0, so the step's report lands in this
# folder. The script runs on in a session of its own; what it prints is appended to <step>.log (a file the app made, so it may read it), and its last
# line is "##EXIT <code>". This prints one line and returns at once (the root service reads one line).
cd "${0%/*}" || { echo "go.sh: no folder"; exit 1; }
case "$1" in check|on|test) ;; *) echo "go.sh: no step $1"; exit 1 ;; esac
# (the step's own lock: a second start would end at once without a report)
[ -d "/dev/thor-npu-$1" ] && { echo "busy $1"; exit 1; }
# (and none while the live demos' helper holds the NPU: the app ends it first)
pidof thor-npu-demo > /dev/null && { echo "busy demo"; exit 1; }
f=$PWD/thor-npu-$1.sh; l=$PWD/$1.log
b=$(sed -n 's/^#: //p' "$f")
[ -n "$b" ] || { echo "go.sh: no script in $f"; exit 1; }
setsid sh -c 'sh -c "$1" "$2" < /dev/null >> "$3" 2>&1; echo "##EXIT $?" >> "$3"' go "$b" "$f" "$l" < /dev/null > /dev/null 2>&1 &
echo "started $1"
