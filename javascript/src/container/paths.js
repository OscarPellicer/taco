import { fail } from "../errors.js";

const FORBIDDEN_COMPONENT = /[<>:"\\|?]/;

/**
 * Validate and return a normalized relative POSIX path. With allowGlob, the
 * last component may declare a variable sequence.
 *
 * @param {unknown} value
 * @param {string} context
 * @param {{ allowGlob?: boolean }} [options]
 * @returns {string}
 */
export function relativePath(value, context, options = {}) {
  if (typeof value !== "string" || value.length === 0) {
    fail("INVALID_PATH", `${context} must be a non-empty string`);
  }
  if (!/^[\x20-\x7e]+$/.test(value)) {
    fail("INVALID_PATH", `${context} must use printable ASCII`);
  }
  if (value.startsWith("/") || value.endsWith("/") || value.includes("\\")) {
    fail("INVALID_PATH", `${context} must be a relative POSIX path`);
  }
  const parts = value.split("/");
  for (const [index, part] of parts.entries()) {
    if (
      part.length === 0 ||
      part === "." ||
      part === ".." ||
      part.endsWith(" ") ||
      part.endsWith(".") ||
      FORBIDDEN_COMPONENT.test(part)
    ) {
      fail("INVALID_PATH", `${context} contains an invalid component ${JSON.stringify(part)}`);
    }
    if (!(options.allowGlob && index === parts.length - 1) && /[*\[\]]/.test(part)) {
      fail("INVALID_PATH", `${context} contains reserved sequence characters`);
    }
  }
  return value;
}

/** @param {string} path */
export function encodeRelativePath(path) {
  return path.split("/").map((part) => encodeURIComponent(part)).join("/");
}

// Levels mirror DATA/: samples lists the samples, sample what is inside each
// one, and sample/<folder> what is inside that folder (spec 5.4).
export const SAMPLES_LEVEL = "samples";
export const SAMPLE_LEVEL = "sample";

/**
 * The METADATA file of a level: sample/before is sample/before.parquet. A
 * TACO 3.0.0 dataset keeps its own file, children__before.parquet (spec 1.2).
 *
 * @param {string} level
 * @param {boolean} [legacy]
 */
export function levelFilename(level, legacy = false) {
  return legacy ? `${legacyLevel(level).replaceAll("/", "__")}.parquet` : `${level}.parquet`;
}

/**
 * The TACO 3.0.0 name of a level: sample for samples, children for sample
 * and children/before for sample/before.
 *
 * @param {string} level
 */
export function legacyLevel(level) {
  if (level === SAMPLES_LEVEL) return "sample";
  return `children${level.slice(SAMPLE_LEVEL.length)}`;
}

/**
 * The 4.0.0 name of a TACO 3.0.0 level, or null when 3.0.0 had no such level.
 *
 * @param {string} level
 */
export function upgradedLevel(level) {
  if (level === "sample") return SAMPLES_LEVEL;
  if (level === "children") return SAMPLE_LEVEL;
  if (level.startsWith("children/") && level.length > "children/".length) {
    return `${SAMPLE_LEVEL}${level.slice("children".length)}`;
  }
  return null;
}

/** @param {string} level Return samples for sample, sample for sample/before, and so on. */
export function parentLevel(level) {
  const slash = level.lastIndexOf("/");
  return slash < 0 ? SAMPLES_LEVEL : level.slice(0, slash);
}

/**
 * The level that holds the rows of a structure path: sample for image.tif,
 * sample/before for before/B02.tif.
 *
 * @param {string} path
 */
export function pathLevel(path) {
  const slash = path.lastIndexOf("/");
  return slash < 0 ? SAMPLE_LEVEL : `${SAMPLE_LEVEL}/${path.slice(0, slash)}`;
}

/** @param {string} path */
export function contractPath(path) {
  const slash = path.indexOf("/");
  return slash < 0 ? "" : path.slice(slash + 1);
}

/** @param {string} path */
export function basename(path) {
  const slash = path.lastIndexOf("/");
  return slash < 0 ? path : path.slice(slash + 1);
}
