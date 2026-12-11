// SPDX-License-Identifier: GPL-3.0-or-later
// Strict allow-list validator & privacy scanner for Thor NPU Kit v1 reports (mirrors schema/report-v1.schema.json & tools/validate_report.py).

export const MAX_REPORT_BYTES = 16384;

export const BIT_CHECK = 1 << 0;
export const BIT_SWITCH_ON = 1 << 1;
export const BIT_SELFTEST_VECTOR = 1 << 2;
export const BIT_SELFTEST_FRAME = 1 << 3;
export const BIT_SELFTEST_TENSOR = 1 << 4;
export const BIT_DSP = 1 << 5;
export const BIT_QNN = 1 << 6;

const FORBIDDEN = [
  "/data/app/", "/data/user/", "/data/media/", "/data/local/",
  "/sdcard/", "/storage/", "/home/", "/users/", "c:\\",
  "~~", "lossless.dll", "android_id", "serialno", "pserverbinder",
];

const ALLOWED_NETS = new Set([
  "artcnn-c4f16", "fsrcnnx-16-0-4-1", "sesr-m5", "sesr-m7", "sesr-m11",
  "quicksrnet-small", "quicksrnet-medium", "quicksrnet-large",
  "quicksrnet-small-guard", "quicksrnet-medium-guard",
]);

function isObj(v) {
  return v !== null && typeof v === "object" && !Array.isArray(v);
}

function isInt(v) {
  return typeof v === "number" && Number.isInteger(v);
}

function isNum(v) {
  return typeof v === "number" && Number.isFinite(v);
}

function checkKeys(obj, required, allowed, path, errors) {
  for (const k of required) {
    if (!(k in obj)) errors.push(`${path}: missing required field '${k}'`);
  }
  for (const k of Object.keys(obj)) {
    if (!allowed.has(k)) errors.push(`${path}: unexpected field '${k}'`);
  }
}

function checkStr(v, path, errors, { nullable = false, min = 0, max = 128, pattern = null, allowAt = false } = {}) {
  if (v === null || v === undefined) {
    if (!nullable) errors.push(`${path}: required string`);
    return;
  }
  if (typeof v !== "string") {
    errors.push(`${path}: expected string`);
    return;
  }
  if (v.length < min || v.length > max) {
    errors.push(`${path}: length ${v.length} outside [${min}, ${max}]`);
  }
  for (let i = 0; i < v.length; i++) {
    const c = v.charCodeAt(i);
    if (c < 32 || c === 127) {
      errors.push(`${path}: contains control characters`);
      break;
    }
  }
  if (!allowAt && v.includes("@")) {
    errors.push(`${path}: '@' forbidden`);
  }
  const low = v.toLowerCase();
  for (const bad of FORBIDDEN) {
    if (low.includes(bad)) {
      errors.push(`${path}: forbidden privacy substring '${bad}'`);
      break;
    }
  }
  if (pattern && !pattern.test(v)) {
    errors.push(`${path}: pattern mismatch`);
  }
}

function checkEnum(v, allowed, path, errors, { nullable = false } = {}) {
  if (v === null || v === undefined) {
    if (!nullable) errors.push(`${path}: required enum`);
    return;
  }
  if (!allowed.includes(v)) {
    errors.push(`${path}: invalid value '${v}'`);
  }
}

function checkIntRange(v, min, max, path, errors, { nullable = false } = {}) {
  if (v === null || v === undefined) {
    if (!nullable) errors.push(`${path}: required integer`);
    return;
  }
  if (!isInt(v) || v < min || v > max) {
    errors.push(`${path}: integer out of range [${min}, ${max}]`);
  }
}

function checkNumRange(v, min, max, path, errors, { nullable = false } = {}) {
  if (v === null || v === undefined) {
    if (!nullable) errors.push(`${path}: required number`);
    return;
  }
  if (!isNum(v) || v < min || v > max) {
    errors.push(`${path}: number out of range [${min}, ${max}]`);
  }
}

function checkBool(v, path, errors, { nullable = false } = {}) {
  if (v === null || v === undefined) {
    if (!nullable) errors.push(`${path}: required boolean`);
    return;
  }
  if (typeof v !== "boolean") {
    errors.push(`${path}: expected boolean`);
  }
}

export function validateReport(report) {
  const errors = [];
  if (!isObj(report)) return ["$: report must be an object"];
  const encoded = new TextEncoder().encode(JSON.stringify(report));
  if (encoded.byteLength > MAX_REPORT_BYTES) {
    return [`$: report exceeds ${MAX_REPORT_BYTES} bytes`];
  }

  checkKeys(
    report,
    ["schema_version", "meta", "device"],
    new Set(["schema_version", "meta", "device", "check", "switch_on", "selftest", "dsp", "qnn_upscalers"]),
    "$",
    errors,
  );
  if (report.schema_version !== 1) errors.push("$.schema_version: must be 1");

  // meta
  const meta = report.meta;
  if (!isObj(meta)) {
    errors.push("$.meta: must be an object");
  } else {
    checkKeys(
      meta,
      ["kit_version", "kit_commit", "modified_build", "qnn_bundled", "engine_revision", "device_class", "source"],
      new Set(["kit_version", "kit_commit", "modified_build", "qnn_bundled", "engine_revision", "device_class", "source"]),
      "$.meta",
      errors,
    );
    checkStr(meta.kit_version, "$.meta.kit_version", errors, { min: 1, max: 32, pattern: /^[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9._-]+)?$/ });
    checkStr(meta.kit_commit, "$.meta.kit_commit", errors, { min: 7, max: 40, pattern: /^[0-9a-f]{7,40}$/ });
    checkBool(meta.modified_build, "$.meta.modified_build", errors);
    checkBool(meta.qnn_bundled, "$.meta.qnn_bundled", errors);
    checkStr(meta.engine_revision, "$.meta.engine_revision", errors, { min: 7, max: 40, pattern: /^[0-9a-f]{7,40}$/ });
    checkEnum(meta.device_class, ["thor", "odin2_portal", "other"], "$.meta.device_class", errors);
    checkEnum(meta.source, ["app", "script"], "$.meta.source", errors);
  }

  // device
  const dev = report.device;
  if (!isObj(dev)) {
    errors.push("$.device: must be an object");
  } else {
    const devKeys = [
      "manufacturer", "model", "soc_manufacturer", "soc_model", "board", "hardware",
      "android_release", "sdk_int", "soc0", "fastrpc_cdsp_node", "fastrpc_adsprpc_node", "libcdsprpc_listed",
    ];
    checkKeys(dev, devKeys, new Set(devKeys), "$.device", errors);
    const idPat = /^[A-Za-z0-9 ._+()/-]+$/;
    checkStr(dev.manufacturer, "$.device.manufacturer", errors, { min: 1, max: 64, pattern: idPat });
    checkStr(dev.model, "$.device.model", errors, { min: 1, max: 64, pattern: idPat });
    checkStr(dev.soc_manufacturer, "$.device.soc_manufacturer", errors, { nullable: true, max: 64, pattern: idPat });
    checkStr(dev.soc_model, "$.device.soc_model", errors, { nullable: true, max: 64, pattern: idPat });
    checkStr(dev.board, "$.device.board", errors, { nullable: true, max: 64, pattern: idPat });
    checkStr(dev.hardware, "$.device.hardware", errors, { nullable: true, max: 64, pattern: idPat });
    checkStr(dev.android_release, "$.device.android_release", errors, { min: 1, max: 32, pattern: /^[A-Za-z0-9 ._+-]+$/ });
    checkIntRange(dev.sdk_int, 31, 99, "$.device.sdk_int", errors);
    if (dev.soc0 !== null) {
      if (!isObj(dev.soc0)) {
        errors.push("$.device.soc0: must be object or null");
      } else {
        checkKeys(dev.soc0, ["machine", "soc_id", "revision"], new Set(["machine", "soc_id", "revision"]), "$.device.soc0", errors);
        checkStr(dev.soc0.machine, "$.device.soc0.machine", errors, { nullable: true, max: 64, pattern: /^[A-Za-z0-9 ._+-]+$/ });
        checkStr(dev.soc0.soc_id, "$.device.soc0.soc_id", errors, { nullable: true, max: 32, pattern: /^[A-Za-z0-9 ._+-]+$/ });
        checkStr(dev.soc0.revision, "$.device.soc0.revision", errors, { nullable: true, max: 32, pattern: /^[A-Za-z0-9 ._+-]+$/ });
      }
    }
    checkEnum(dev.fastrpc_cdsp_node, ["there", "hidden", "not_there", "other"], "$.device.fastrpc_cdsp_node", errors);
    checkEnum(dev.fastrpc_adsprpc_node, ["there", "hidden", "not_there", "other"], "$.device.fastrpc_adsprpc_node", errors);
    checkEnum(dev.libcdsprpc_listed, ["listed", "not_listed", "unreadable"], "$.device.libcdsprpc_listed", errors);
  }

  // check
  if (report.check !== undefined && report.check !== null) {
    validateCheck(report.check, errors);
  }
  // switch_on
  if (report.switch_on !== undefined && report.switch_on !== null) {
    if (!isObj(report.switch_on)) {
      errors.push("$.switch_on: must be object or null");
    } else {
      checkKeys(report.switch_on, ["status", "loaded_module"], new Set(["status", "loaded_module"]), "$.switch_on", errors);
      checkEnum(report.switch_on.status, ["on", "not_on", "not_run"], "$.switch_on.status", errors);
      checkBool(report.switch_on.loaded_module, "$.switch_on.loaded_module", errors, { nullable: true });
    }
  }
  // selftest
  if (report.selftest !== undefined && report.selftest !== null) {
    validateSelftest(report.selftest, errors);
  }
  // dsp
  if (report.dsp !== undefined && report.dsp !== null) {
    validateDsp(report.dsp, errors);
  }
  // qnn_upscalers
  if (report.qnn_upscalers !== undefined && report.qnn_upscalers !== null) {
    validateQnn(report.qnn_upscalers, errors);
  }

  if (errors.length > 0) return errors;

  // Cross-field consistency rules
  const isThor = dev.manufacturer === "AYN" && dev.model === "AYN Thor";
  const isPortal = dev.manufacturer === "AYN" && dev.model === "Odin2 Portal";
  if (meta.device_class === "thor" && !isThor) {
    errors.push("$.meta.device_class: 'thor' requires AYN / AYN Thor");
  }
  if (meta.device_class === "odin2_portal" && !isPortal) {
    errors.push("$.meta.device_class: 'odin2_portal' requires AYN / Odin2 Portal");
  }
  if (meta.device_class === "other" && (isThor || isPortal)) {
    errors.push(`$.meta.device_class: ${dev.model} must use '${isThor ? "thor" : "odin2_portal"}'`);
  }
  if (meta.device_class === "other") {
    if (report.check != null || report.switch_on != null || report.selftest != null || report.qnn_upscalers != null) {
      errors.push("$: other-device reports may only include device and dsp");
    }
  } else if (report.check == null && report.selftest == null && report.dsp == null && report.qnn_upscalers == null) {
    errors.push(`$: ${meta.device_class} report must include at least one check or benchmark section`);
  }
  return errors;
}

function validateCheck(c, errors) {
  if (!isObj(c)) { errors.push("$.check: must be object"); return; }
  const req = [
    "version", "result", "firmware", "vendor_build", "kernel", "selinux", "root_context",
    "bootloader_state", "verified_boot", "chip_machine", "chip_soc_id", "chip_revision", "chip_sku",
    "nsp", "subset_parts", "npu_dt_nodes", "cdsp_state", "cdsp_firmware_present", "npu_thermal_sensors",
    "kernel_symbols_ok", "missing_kernel_symbols", "module_crc_fit", "mismatched_crc_symbols",
    "loader_attached", "loader_start_switch", "modules_enabled", "other_remoteprocs",
  ];
  checkKeys(c, req, new Set(req), "$.check", errors);
  checkIntRange(c.version, 4, 99, "$.check.version", errors);
  checkEnum(c.result, ["eligible", "offline", "running", "blocked", "unknown"], "$.check.result", errors);
  checkStr(c.firmware, "$.check.firmware", errors, { min: 1, max: 128, pattern: /^[A-Za-z0-9 ._:/+-]+$/ });
  checkStr(c.vendor_build, "$.check.vendor_build", errors, { nullable: true, max: 160, pattern: /^[A-Za-z0-9 ._:/+-]+$/ });
  checkStr(c.kernel, "$.check.kernel", errors, { min: 1, max: 96, pattern: /^[A-Za-z0-9 ._+-]+$/ });
  checkEnum(c.selinux, ["Permissive", "Enforcing", "unknown"], "$.check.selinux", errors);
  checkEnum(c.root_context, ["pservice", "magisk", "su", "init", "shell", "other", "unknown"], "$.check.root_context", errors);
  checkEnum(c.bootloader_state, ["locked", "unlocked", "unknown"], "$.check.bootloader_state", errors);
  checkEnum(c.verified_boot, ["green", "yellow", "orange", "red", "unknown"], "$.check.verified_boot", errors);
  checkStr(c.chip_machine, "$.check.chip_machine", errors, { nullable: true, max: 64, pattern: /^[A-Za-z0-9 ._+-]+$/ });
  checkStr(c.chip_soc_id, "$.check.chip_soc_id", errors, { nullable: true, max: 32, pattern: /^[A-Za-z0-9 ._+-]+$/ });
  checkStr(c.chip_revision, "$.check.chip_revision", errors, { nullable: true, max: 32, pattern: /^[A-Za-z0-9 ._+-]+$/ });
  checkStr(c.chip_sku, "$.check.chip_sku", errors, { nullable: true, max: 64, pattern: /^[A-Za-z0-9 ._+-]+$/ });
  checkStr(c.nsp, "$.check.nsp", errors, { nullable: true, max: 32, pattern: /^[A-Za-z0-9xX._-]+$/ });
  checkStr(c.subset_parts, "$.check.subset_parts", errors, { nullable: true, max: 32, pattern: /^[A-Za-z0-9xX._-]+$/ });
  if (!Array.isArray(c.npu_dt_nodes) || c.npu_dt_nodes.length > 4) {
    errors.push("$.check.npu_dt_nodes: invalid array");
  } else {
    c.npu_dt_nodes.forEach((n, i) => {
      if (!isObj(n)) { errors.push(`$.check.npu_dt_nodes[${i}]: must be object`); return; }
      checkKeys(n, ["node", "compatible", "status"], new Set(["node", "compatible", "status"]), `$.check.npu_dt_nodes[${i}]`, errors);
      checkStr(n.node, `$.check.npu_dt_nodes[${i}].node`, errors, { min: 1, max: 64, pattern: /^[A-Za-z0-9._@+-]+$/, allowAt: true });
      checkStr(n.compatible, `$.check.npu_dt_nodes[${i}].compatible`, errors, { nullable: true, max: 64, pattern: /^[A-Za-z0-9,._+-]+$/ });
      checkStr(n.status, `$.check.npu_dt_nodes[${i}].status`, errors, { min: 1, max: 32, pattern: /^[A-Za-z0-9._-]+$/ });
    });
  }
  checkEnum(c.cdsp_state, ["absent", "offline", "running", "attached", "suspended", "crashed", "unknown"], "$.check.cdsp_state", errors);
  checkBool(c.cdsp_firmware_present, "$.check.cdsp_firmware_present", errors);
  checkIntRange(c.npu_thermal_sensors, 0, 64, "$.check.npu_thermal_sensors", errors, { nullable: true });
  checkBool(c.kernel_symbols_ok, "$.check.kernel_symbols_ok", errors);
  for (const [k, max] of [["missing_kernel_symbols", 8], ["mismatched_crc_symbols", 8]]) {
    if (!Array.isArray(c[k]) || c[k].length > max) {
      errors.push(`$.check.${k}: invalid array`);
    } else {
      c[k].forEach((s, i) => checkStr(s, `$.check.${k}[${i}]`, errors, { min: 1, max: 64, pattern: /^[A-Za-z0-9_]+$/ }));
    }
  }
  checkEnum(c.module_crc_fit, ["yes", "no", "unknown"], "$.check.module_crc_fit", errors);
  checkBool(c.loader_attached, "$.check.loader_attached", errors, { nullable: true });
  checkBool(c.loader_start_switch, "$.check.loader_start_switch", errors, { nullable: true });
  checkEnum(c.modules_enabled, ["yes", "no", "unknown"], "$.check.modules_enabled", errors);
  if (!Array.isArray(c.other_remoteprocs) || c.other_remoteprocs.length > 12) {
    errors.push("$.check.other_remoteprocs: invalid array");
  } else {
    c.other_remoteprocs.forEach((rp, i) => {
      if (!isObj(rp)) { errors.push(`$.check.other_remoteprocs[${i}]: must be object`); return; }
      checkKeys(rp, ["name", "state"], new Set(["name", "state"]), `$.check.other_remoteprocs[${i}]`, errors);
      checkEnum(rp.name, ["spss", "adsp", "mss", "cdsp", "slpi", "wpss", "other"], `$.check.other_remoteprocs[${i}].name`, errors);
      checkEnum(rp.state, ["running", "offline", "attached", "suspended", "crashed", "unknown"], `$.check.other_remoteprocs[${i}].state`, errors);
    });
  }
}

function validateSelftest(s, errors) {
  if (!isObj(s)) { errors.push("$.selftest: must be object"); return; }
  checkKeys(s, ["version", "vector", "frame", "tensor"], new Set(["version", "firmware_matches_check", "vector", "frame", "tensor"]), "$.selftest", errors);
  checkIntRange(s.version, 4, 99, "$.selftest.version", errors);
  if ("firmware_matches_check" in s) checkBool(s.firmware_matches_check, "$.selftest.firmware_matches_check", errors, { nullable: true });

  // vector
  if (!isObj(s.vector)) {
    errors.push("$.selftest.vector: must be object");
  } else {
    checkKeys(s.vector, ["status", "corners"], new Set(["status", "corners"]), "$.selftest.vector", errors);
    checkEnum(s.vector.status, ["exact_all", "exact_default", "incomplete", "fault", "not_run"], "$.selftest.vector.status", errors);
    if (!Array.isArray(s.vector.corners) || s.vector.corners.length > 4) {
      errors.push("$.selftest.vector.corners: invalid array");
    } else {
      s.vector.corners.forEach((c, i) => {
        if (!isObj(c)) { errors.push(`$.selftest.vector.corners[${i}]: must be object`); return; }
        checkKeys(c, ["speed", "status"], new Set(["speed", "status", "answers", "millions", "wrong_pictures", "same_every_time"]), `$.selftest.vector.corners[${i}]`, errors);
        checkEnum(c.speed, ["highest", "high", "normal", "default"], `$.selftest.vector.corners[${i}].speed`, errors);
        checkEnum(c.status, ["exact", "wrong", "failed", "skipped"], `$.selftest.vector.corners[${i}].status`, errors);
        if ("answers" in c) checkIntRange(c.answers, 0, 1000000, `$.selftest.vector.corners[${i}].answers`, errors, { nullable: true });
        if ("millions" in c) checkNumRange(c.millions, 0, 100000, `$.selftest.vector.corners[${i}].millions`, errors, { nullable: true });
        if ("wrong_pictures" in c) checkIntRange(c.wrong_pictures, 0, 1000000, `$.selftest.vector.corners[${i}].wrong_pictures`, errors, { nullable: true });
        if ("same_every_time" in c) checkBool(c.same_every_time, `$.selftest.vector.corners[${i}].same_every_time`, errors, { nullable: true });
      });
    }
  }

  // frame
  if (!isObj(s.frame)) {
    errors.push("$.selftest.frame: must be object");
  } else {
    const allowed = new Set(["status", "hvx_units", "vtcm_mb", "timings", "psnr_db", "repeat_baseline_db", "picture_verdict", "repeats_same", "repeats_total", "motion_checksum"]);
    checkKeys(s.frame, ["status", "timings"], allowed, "$.selftest.frame", errors);
    checkEnum(s.frame.status, ["works", "fault", "incomplete", "skipped_no_dll", "not_run"], "$.selftest.frame.status", errors);
    if ("hvx_units" in s.frame) checkIntRange(s.frame.hvx_units, 0, 64, "$.selftest.frame.hvx_units", errors, { nullable: true });
    if ("vtcm_mb" in s.frame) checkIntRange(s.frame.vtcm_mb, 0, 1024, "$.selftest.frame.vtcm_mb", errors, { nullable: true });
    if (!Array.isArray(s.frame.timings) || s.frame.timings.length > 4) {
      errors.push("$.selftest.frame.timings: invalid array");
    } else {
      const seen = new Set();
      s.frame.timings.forEach((t, i) => {
        if (!isObj(t)) { errors.push(`$.selftest.frame.timings[${i}]: must be object`); return; }
        const req = ["multiplier", "from_fps", "to_fps", "mean_ms", "budget_ms", "longest_ms", "verdict"];
        checkKeys(t, req, new Set(req), `$.selftest.frame.timings[${i}]`, errors);
        checkEnum(t.multiplier, [2, 3, 4], `$.selftest.frame.timings[${i}].multiplier`, errors);
        if (seen.has(t.multiplier)) errors.push("$.selftest.frame.timings: duplicate multiplier");
        seen.add(t.multiplier);
        checkIntRange(t.from_fps, 1, 240, `$.selftest.frame.timings[${i}].from_fps`, errors);
        checkIntRange(t.to_fps, 1, 480, `$.selftest.frame.timings[${i}].to_fps`, errors);
        checkNumRange(t.mean_ms, 0, 5000, `$.selftest.frame.timings[${i}].mean_ms`, errors);
        checkNumRange(t.budget_ms, 0, 5000, `$.selftest.frame.timings[${i}].budget_ms`, errors);
        checkNumRange(t.longest_ms, 0, 5000, `$.selftest.frame.timings[${i}].longest_ms`, errors);
        checkEnum(t.verdict, ["fast_enough", "too_slow", "other"], `$.selftest.frame.timings[${i}].verdict`, errors);
      });
    }
    if ("psnr_db" in s.frame) checkNumRange(s.frame.psnr_db, 0, 120, "$.selftest.frame.psnr_db", errors, { nullable: true });
    if ("repeat_baseline_db" in s.frame) checkNumRange(s.frame.repeat_baseline_db, 0, 120, "$.selftest.frame.repeat_baseline_db", errors, { nullable: true });
    if ("picture_verdict" in s.frame) checkEnum(s.frame.picture_verdict, ["good", "bad"], "$.selftest.frame.picture_verdict", errors, { nullable: true });
    if ("repeats_same" in s.frame) checkIntRange(s.frame.repeats_same, 0, 1000, "$.selftest.frame.repeats_same", errors, { nullable: true });
    if ("repeats_total" in s.frame) checkIntRange(s.frame.repeats_total, 0, 1000, "$.selftest.frame.repeats_total", errors, { nullable: true });
    if (s.frame.repeats_same != null && s.frame.repeats_total != null && s.frame.repeats_same > s.frame.repeats_total) {
      errors.push("$.selftest.frame.repeats_same: exceeds repeats_total");
    }
    if ("motion_checksum" in s.frame) checkStr(s.frame.motion_checksum, "$.selftest.frame.motion_checksum", errors, { nullable: true, min: 8, max: 8, pattern: /^[0-9a-f]{8}$/ });
  }

  // tensor (coarser only: no per-block die coordinates)
  if (!isObj(s.tensor)) {
    errors.push("$.selftest.tensor: must be object");
  } else {
    checkKeys(s.tensor, ["status", "widths"], new Set(["status", "system_qnn_interface", "system_qnn_build", "widths"]), "$.selftest.tensor", errors);
    checkEnum(s.tensor.status, ["exact", "fault", "partial", "not_run"], "$.selftest.tensor.status", errors);
    if ("system_qnn_interface" in s.tensor) checkStr(s.tensor.system_qnn_interface, "$.selftest.tensor.system_qnn_interface", errors, { nullable: true, max: 32, pattern: /^[0-9]+\.[0-9]+\.[0-9]+$/ });
    if ("system_qnn_build" in s.tensor) checkStr(s.tensor.system_qnn_build, "$.selftest.tensor.system_qnn_build", errors, { nullable: true, max: 64, pattern: /^[A-Za-z0-9._-]+$/ });
    if (!Array.isArray(s.tensor.widths) || s.tensor.widths.length > 4) {
      errors.push("$.selftest.tensor.widths: invalid array");
    } else {
      const seen = new Set();
      const wAllowed = new Set(["channels", "status", "checked_millions", "wrong_count", "one_in", "affected_places", "total_places", "repeat_status", "channel_mod8_mask", "bit_pattern"]);
      s.tensor.widths.forEach((w, i) => {
        if (!isObj(w)) { errors.push(`$.selftest.tensor.widths[${i}]: must be object`); return; }
        checkKeys(w, ["channels", "status"], wAllowed, `$.selftest.tensor.widths[${i}]`, errors);
        checkEnum(w.channels, [8, 16, 24, 32], `$.selftest.tensor.widths[${i}].channels`, errors);
        if (seen.has(w.channels)) errors.push("$.selftest.tensor.widths: duplicate channel width");
        seen.add(w.channels);
        checkEnum(w.status, ["exact", "wrong", "failed", "crashed"], `$.selftest.tensor.widths[${i}].status`, errors);
        if ("checked_millions" in w) checkNumRange(w.checked_millions, 0, 10000, `$.selftest.tensor.widths[${i}].checked_millions`, errors, { nullable: true });
        if ("wrong_count" in w) checkIntRange(w.wrong_count, 0, 100000000000, `$.selftest.tensor.widths[${i}].wrong_count`, errors, { nullable: true });
        if ("one_in" in w) checkIntRange(w.one_in, 1, 100000000000, `$.selftest.tensor.widths[${i}].one_in`, errors, { nullable: true });
        if ("affected_places" in w) checkIntRange(w.affected_places, 0, 100000, `$.selftest.tensor.widths[${i}].affected_places`, errors, { nullable: true });
        if ("total_places" in w) checkIntRange(w.total_places, 0, 100000, `$.selftest.tensor.widths[${i}].total_places`, errors, { nullable: true });
        if ("repeat_status" in w) checkEnum(w.repeat_status, ["same", "varied", "unknown"], `$.selftest.tensor.widths[${i}].repeat_status`, errors, { nullable: true });
        if ("channel_mod8_mask" in w) checkIntRange(w.channel_mod8_mask, 0, 255, `$.selftest.tensor.widths[${i}].channel_mod8_mask`, errors, { nullable: true });
        if ("bit_pattern" in w) checkStr(w.bit_pattern, `$.selftest.tensor.widths[${i}].bit_pattern`, errors, { nullable: true, max: 16, pattern: /^(and|or):[0-7],[0-7]$/ });
      });
    }
  }
}

function validateDsp(d, errors) {
  if (!isObj(d)) { errors.push("$.dsp: must be object"); return; }
  const allowed = new Set([
    "library_loaded", "symbol_found", "answered", "generation",
    "arch_ver", "unsigned_pd", "hvx_64b", "hvx_128b", "vtcm_page_bytes", "vtcm_count",
    "hmx_depth", "hmx_spatial", "async_fastrpc", "status_notification", "dsp_image", "domain_support",
    "refused_attrs", "mean_query_ms",
  ]);
  checkKeys(d, ["library_loaded", "symbol_found", "answered", "generation", "refused_attrs"], allowed, "$.dsp", errors);
  checkBool(d.library_loaded, "$.dsp.library_loaded", errors);
  checkBool(d.symbol_found, "$.dsp.symbol_found", errors, { nullable: true });
  checkBool(d.answered, "$.dsp.answered", errors);
  checkStr(d.generation, "$.dsp.generation", errors, { nullable: true, min: 3, max: 3, pattern: /^V[6-9][0-9]$/ });
  for (const k of ["arch_ver", "unsigned_pd", "hvx_64b", "hvx_128b", "vtcm_page_bytes", "vtcm_count",
    "hmx_depth", "hmx_spatial", "async_fastrpc", "status_notification", "dsp_image", "domain_support"]) {
    if (k in d) checkIntRange(d[k], 0, 4294967295, `$.dsp.${k}`, errors, { nullable: true });
  }
  if (!Array.isArray(d.refused_attrs) || d.refused_attrs.length > 16) {
    errors.push("$.dsp.refused_attrs: invalid array");
  } else {
    d.refused_attrs.forEach((x, i) => checkIntRange(x, 0, 64, `$.dsp.refused_attrs[${i}]`, errors));
  }
  if ("mean_query_ms" in d) checkNumRange(d.mean_query_ms, 0, 60000, "$.dsp.mean_query_ms", errors, { nullable: true });
}

function validateQnn(q, errors) {
  if (!isObj(q)) { errors.push("$.qnn_upscalers: must be object"); return; }
  checkKeys(q, ["qnn_interface", "qnn_build", "ok", "of", "networks"], new Set(["qnn_interface", "qnn_build", "firmware_matches_check", "ok", "of", "networks"]), "$.qnn_upscalers", errors);
  checkStr(q.qnn_interface, "$.qnn_upscalers.qnn_interface", errors, { nullable: true, max: 32, pattern: /^2\.[0-9]+$/ });
  checkStr(q.qnn_build, "$.qnn_upscalers.qnn_build", errors, { nullable: true, max: 64, pattern: /^[A-Za-z0-9._-]+$/ });
  if ("firmware_matches_check" in q) checkBool(q.firmware_matches_check, "$.qnn_upscalers.firmware_matches_check", errors, { nullable: true });
  checkIntRange(q.ok, 0, 32, "$.qnn_upscalers.ok", errors);
  checkIntRange(q.of, 1, 32, "$.qnn_upscalers.of", errors);
  if (isInt(q.ok) && isInt(q.of) && q.ok > q.of) errors.push("$.qnn_upscalers.ok: exceeds of");
  if (!Array.isArray(q.networks) || q.networks.length < 1 || q.networks.length > 16) {
    errors.push("$.qnn_upscalers.networks: invalid array");
  } else {
    const seen = new Set();
    const nAllowed = new Set([
      "id", "status", "prepare_ms", "exec_mean_ms", "exec_longest_ms", "copy_in_ms", "copy_out_ms", "whole_run_ms",
      "psnr_npu_db", "psnr_ref_db", "psnr_bilinear_db", "pct_over_1_from_ref", "largest_layer_diff", "repeats_differ",
    ]);
    q.networks.forEach((n, i) => {
      if (!isObj(n)) { errors.push(`$.qnn_upscalers.networks[${i}]: must be object`); return; }
      checkKeys(n, ["id", "status"], nAllowed, `$.qnn_upscalers.networks[${i}]`, errors);
      if (typeof n.id !== "string" || !ALLOWED_NETS.has(n.id)) errors.push(`$.qnn_upscalers.networks[${i}].id: unknown network`);
      if (seen.has(n.id)) errors.push("$.qnn_upscalers.networks: duplicate network id");
      seen.add(n.id);
      checkEnum(n.status, ["ok", "failed", "refused", "not_tested"], `$.qnn_upscalers.networks[${i}].status`, errors);
      if ("prepare_ms" in n) checkNumRange(n.prepare_ms, 0, 600000, `$.qnn_upscalers.networks[${i}].prepare_ms`, errors, { nullable: true });
      for (const k of ["exec_mean_ms", "exec_longest_ms", "copy_in_ms", "copy_out_ms", "whole_run_ms"]) {
        if (k in n) checkNumRange(n[k], 0, 10000, `$.qnn_upscalers.networks[${i}].${k}`, errors, { nullable: true });
      }
      for (const k of ["psnr_npu_db", "psnr_ref_db", "psnr_bilinear_db"]) {
        if (k in n) checkNumRange(n[k], 0, 120, `$.qnn_upscalers.networks[${i}].${k}`, errors, { nullable: true });
      }
      if ("pct_over_1_from_ref" in n) checkNumRange(n.pct_over_1_from_ref, 0, 100, `$.qnn_upscalers.networks[${i}].pct_over_1_from_ref`, errors, { nullable: true });
      if ("largest_layer_diff" in n) checkIntRange(n.largest_layer_diff, 0, 255, `$.qnn_upscalers.networks[${i}].largest_layer_diff`, errors, { nullable: true });
      if ("repeats_differ" in n) checkBool(n.repeats_differ, `$.qnn_upscalers.networks[${i}].repeats_differ`, errors, { nullable: true });
    });
  }
}

export function sectionMask(report) {
  let mask = 0;
  if (report.check != null) mask |= BIT_CHECK;
  if (report.switch_on != null && (report.switch_on.status === "on" || report.switch_on.status === "not_on")) {
    mask |= BIT_SWITCH_ON;
  }
  if (report.selftest != null) {
    if (report.selftest.vector?.status && report.selftest.vector.status !== "not_run") mask |= BIT_SELFTEST_VECTOR;
    if (["works", "fault", "incomplete"].includes(report.selftest.frame?.status)) mask |= BIT_SELFTEST_FRAME;
    if (report.selftest.tensor?.status && report.selftest.tensor.status !== "not_run") mask |= BIT_SELFTEST_TENSOR;
  }
  if (report.dsp != null) mask |= BIT_DSP;
  if (report.qnn_upscalers != null) mask |= BIT_QNN;
  return mask;
}

export function firmwareKey(report) {
  if (report.check?.firmware) return `${report.meta.device_class}:${report.check.firmware}`;
  const d = report.device;
  return `${report.meta.device_class}:${d.manufacturer}:${d.model}:api${d.sdk_int}`;
}

export function compareSemver(a, b) {
  const pa = String(a).split("-")[0].split(".").map((n) => parseInt(n, 10) || 0);
  const pb = String(b).split("-")[0].split(".").map((n) => parseInt(n, 10) || 0);
  for (let i = 0; i < 3; i++) {
    const diff = (pa[i] || 0) - (pb[i] || 0);
    if (diff !== 0) return diff;
  }
  return 0;
}

export function stableStringify(v) {
  if (v === null || typeof v !== "object") return JSON.stringify(v);
  if (Array.isArray(v)) return "[" + v.map(stableStringify).join(",") + "]";
  const keys = Object.keys(v).sort();
  return "{" + keys.map((k) => JSON.stringify(k) + ":" + stableStringify(v[k])).join(",") + "}";
}
