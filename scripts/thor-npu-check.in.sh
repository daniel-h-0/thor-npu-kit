#!/system/bin/sh
# Thor NPU check. Use the packed dist file for the settings menu. This check replaces thor-npu-check.txt and never starts the cDSP.
VERSION=4
[ "$(id -u)" = 0 ] || { echo "Run the packed check from Thor settings"; exit 1; }
@IDENTITY@
# (not an AYN Thor: nothing is written, not even the report; this one line is the whole answer, and the root service reads one line)
is_thor "$(prop ro.product.manufacturer)" "$(prop ro.product.model)" || {
  echo "RESULT: not-thor: this is not an AYN Thor ($(prop ro.product.manufacturer), $(prop ro.product.model)): nothing was written or changed"; exit 0; }
here=$(cd "$(dirname "$0")" && pwd); out=""
for d in "$here" /data/media/0/Download /sdcard/Download /data/local/tmp; do
  if ( : > "$d/thor-npu-check.txt" ) 2>/dev/null; then out="$d/thor-npu-check.txt"; break; fi
done
# AYN's root service makes its files readable by root alone: make the answer an ordinary file of its folder, which the Files app can open
mine() { chmod 664 "$1"; chown "$(stat -c %u:%g "$(dirname "$1")")" "$1"; } 2>/dev/null
@PREFLIGHT@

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

  preflight
  echo "RESULT: $result"
  echo "ANSWER: $reason."
}
[ -n "$out" ] || { echo "Could not create the report"; exit 1; }
report > "$out" 2>&1 || exit 1
mine "$out"
cat "$out"
