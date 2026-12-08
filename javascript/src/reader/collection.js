import { parseCollection } from "../contract/collection.js";
import { fail, TacoError } from "../errors.js";

// The native reader's limit.
export const COLLECTION_LIMIT = 64 * 1024 * 1024;

/** @param {number} size @param {string} source */
export function checkCollectionSize(size, source) {
  if (size > COLLECTION_LIMIT) fail("INVALID_COLLECTION", `COLLECTION.json is larger than 64 MiB, refusing to read it: ${source}`);
}

/**
 * Parse and validate a collection document.
 *
 * @param {Uint8Array} bytes
 * @param {string} source
 */
export function parseCollectionJson(bytes, source) {
  checkCollectionSize(bytes.length, source);
  let value;
  let text;
  try {
    // Keep a byte order mark, so JSON.parse rejects it as the native reader does.
    text = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(bytes);
    value = JSON.parse(text);
  } catch (error) {
    fail("INVALID_COLLECTION", `could not parse ${source}: ${error instanceof Error ? error.message : error}`);
  }
  const repeated = repeatedKey(text);
  if (repeated !== undefined) fail("INVALID_COLLECTION", `${source} repeats the key ${JSON.stringify(repeated)}`);
  return parseCollection(value);
}

/**
 * The first key an object of valid JSON text repeats; JSON.parse keeps its last value.
 *
 * @param {string} text
 * @returns {string | undefined}
 */
function repeatedKey(text) {
  /** @type {Array<Set<string> | null>} */
  const stack = [];
  for (let start = 0; start < text.length; start++) {
    const char = text[start];
    if (char === "{") stack.push(new Set());
    else if (char === "[") stack.push(null);
    else if (char === "}" || char === "]") stack.pop();
    else if (char === '"') {
      let end = start + 1;
      while (text[end] !== '"') end += text[end] === "\\" ? 2 : 1;
      const keys = stack.at(-1);
      let next = end + 1;
      while (text[next] === " " || text[next] === "\t" || text[next] === "\n" || text[next] === "\r") next++;
      if (keys && text[next] === ":") {
        const key = JSON.parse(text.slice(start, end + 1));
        if (keys.has(key)) return key;
        keys.add(key);
      }
      start = end;
    }
  }
  return undefined;
}

/**
 * Load one remote collection document.
 *
 * @param {import("../container/http.js").HttpClient} client
 * @param {string} url
 */
export async function loadCollection(client, url) {
  let bytes;
  try {
    bytes = await client.get(url, COLLECTION_LIMIT);
  } catch (error) {
    if (error instanceof TacoError && error.code === "FULL_RESPONSE_TOO_LARGE") checkCollectionSize(Infinity, url);
    throw error;
  }
  return parseCollectionJson(bytes, url);
}
