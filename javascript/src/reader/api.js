import { Dataset } from "./dataset.js";
import { HttpClient } from "../container/http.js";
import { LEGACY_TACO_VERSION, SUPPORTED_TACO_VERSION } from "../contract/collection.js";
import { openSource } from "./source.js";

/** @typedef {typeof globalThis.fetch} FetchFunction */

/**
 * @typedef {object} OpenOptions
 * @property {"auto" | "folder" | "zip" | "tacocat"} [container]
 * @property {FetchFunction} [fetch]
 * @property {RequestInit} [requestInit]
 *
 * @typedef {import("./dataset.js").ReadOptions} ReadOptions
 * @typedef {import("./dataset.js").ReadLevelOptions} ReadLevelOptions
 * @typedef {ReadOptions & OpenOptions} SourceReadOptions
 */

/**
 * Open a remote TACO FOLDER, ZIP, or TACOCAT dataset.
 *
 * @param {string} source
 * @param {OpenOptions} [options]
 * @returns {Promise<Dataset>}
 */
export async function openDataset(source, options = {}) {
  if (options === null || typeof options !== "object" || Array.isArray(options)) {
    throw new TypeError("taco: open options must be an object");
  }
  const client = new HttpClient({ fetch: options.fetch, requestInit: options.requestInit });
  const resolved = await openSource(source, client, options.container ?? "auto");
  if (resolved.parsed.legacy) console.warn(legacyWarning(String(source)));
  return new Dataset(resolved, client);
}

/** @type {Record<string, string>} */
const SHORT_ESCAPES = { "\\": "\\\\", "'": "\\'", "\n": "\\n", "\r": "\\r", "\t": "\\t" };

/**
 * Quote text as a Python string literal that evaluates back to it. The Python,
 * R and Julia readers quote the same way: backslash, quote, control characters
 * and lone surrogates are escaped, everything else is kept.
 *
 * @param {string} text
 */
export function pythonString(text) {
  let quoted = "'";
  // for...of walks code points and yields a lone surrogate on its own.
  for (const char of text) {
    const code = /** @type {number} */ (char.codePointAt(0));
    if (char in SHORT_ESCAPES) quoted += SHORT_ESCAPES[char];
    else if (code < 0x20 || (code >= 0x7f && code <= 0x9f)) quoted += `\\x${code.toString(16).padStart(2, "0")}`;
    else if (code >= 0xd800 && code <= 0xdfff) quoted += `\\u${code.toString(16)}`;
    else quoted += char;
  }
  return `${quoted}'`;
}

/**
 * The warning for a TACO 3.0.0 source, with the Python call that converts it.
 *
 * @param {string} source
 */
export function legacyWarning(source) {
  return (
    `${source} is a TACO ${LEGACY_TACO_VERSION} dataset, which taco reads only until version 1.0.0. ` +
    `Convert it to TACO ${SUPPORTED_TACO_VERSION} in Python with ` +
    `taco.export(${pythonString(source)}, output, sql='SELECT * FROM samples').`
  );
}

/**
 * Open and read a remote TACO dataset in one call.
 *
 * @param {string} source
 * @param {SourceReadOptions} [options]
 */
export async function read(source, options = {}) {
  if (options === null || typeof options !== "object" || Array.isArray(options)) {
    throw new TypeError("taco: read options must be an object");
  }
  const dataset = await openDataset(source, {
    container: options.container,
    fetch: options.fetch,
    requestInit: options.requestInit,
  });
  return dataset.read({
    layout: options.layout,
    idx: options.idx,
    level: options.level,
    files: options.files,
    location: options.location,
    filter: options.filter,
  });
}

export { Dataset } from "./dataset.js";
