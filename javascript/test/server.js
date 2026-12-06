import http from "node:http";
import { readFile } from "node:fs/promises";

const data = new URL("../../core/tests/data/", import.meta.url);
const fixturePath = new URL("../../r/tests/testthat/data/taco.zip", import.meta.url);

/** @param {string | URL} path */
async function bytes(path) {
  return new Uint8Array(await readFile(new URL(path, data)));
}

/**
 * The files of a TACOCAT catalog, by their path below .tacocat/.
 *
 * @param {string} directory
 * @param {string[]} names
 */
async function catalogFiles(directory, names) {
  return new Map(await Promise.all(names.map(async (name) => [name, await bytes(`${directory}/.tacocat/${name}`)])));
}

/**
 * Start a local HTTP server with ZIP, virtual FOLDER and TACOCAT views of the
 * 4.0.0 fixtures and of their frozen 3.0.0 copies.
 */
export async function fixtureServer() {
  const archive = new Uint8Array(await readFile(fixturePath));
  const nested = await bytes("taco_nested.zip");
  const optional = await bytes("taco_optional.zip");
  const rumi = await bytes("taco_rumi.zip");
  const legacy = await bytes("v3/taco_reader.zip");
  const legacyNested = await bytes("v3/taco_nested.zip");
  const rumiEntries = storedEntries(rumi);
  const nestedEntries = storedEntries(nested);
  const catalog = await catalogFiles("taco_cat", ["COLLECTION.json", "samples.parquet", "sample.parquet"]);
  const legacyCatalog = await catalogFiles("v3/taco_cat", ["COLLECTION.json", "sample.parquet", "children.parquet"]);
  // A TACOCAT view of the nested fixture: its levels are readable, but its
  // rows name no source file.
  const nestedCatalog = new Map([...nestedEntries]
    .filter(([name]) => name.startsWith("METADATA/"))
    .map(([name, value]) => [name.slice("METADATA/".length), value]));
  const nestedCollection = JSON.parse(new TextDecoder().decode(nestedEntries.get("COLLECTION.json")));
  nestedCatalog.set("COLLECTION.json", new TextEncoder().encode(JSON.stringify({
    ...nestedCollection,
    "taco:sources": { samples: 3, partitions: [{ file: "nested.zip", samples: 3 }] },
  })));
  const entries = storedEntries(archive);
  const collection = JSON.parse(new TextDecoder().decode(entries.get("COLLECTION.json")));
  const collisionCollection = new TextEncoder().encode(JSON.stringify({
    ...collection,
    "taco:structure": ["image_bin", "mask.bin"],
    "taco:metadata": {
      ...collection["taco:metadata"],
      samples: {
        ...collection["taco:metadata"].samples,
        "image_bin:location": { type: "string", nullable: false, description: "" },
      },
    },
  }));
  /** @type {Map<string, Uint8Array>} */
  const zips = new Map([
    ["/dataset.zip", archive],
    ["/dataset", archive],
    ["/nested.zip", nested],
    ["/optional.zip", optional],
    ["/rumi.zip", rumi],
    ["/v3/dataset.zip", legacy],
    ["/v3/nested.zip", legacyNested],
  ]);
  // Directories served from a map of their files, as FOLDER and TACOCAT.
  /** @type {Map<string, Map<string, Uint8Array>>} */
  const directories = new Map([
    ["/rumi-folder/", rumiEntries],
    ["/folder/", entries],
    ["/collision/", new Map([...entries, ["COLLECTION.json", collisionCollection]])],
    ["/nested-folder/", nestedEntries],
    ["/v3/folder/", storedEntries(legacyNested)],
    ["/catalog/.tacocat/", catalog],
    ["/nested-catalog/.tacocat/", nestedCatalog],
    ["/v3/catalog/.tacocat/", legacyCatalog],
  ]);
  /** @type {{ path: string, range: string | undefined }[]} */
  const requests = [];

  const server = http.createServer((request, response) => {
    const path = new URL(request.url ?? "/", "http://fixture.test").pathname;
    requests.push({ path, range: request.headers.range });
    const zip = zips.get(path);
    if (zip) return serve(response, zip, request.headers.range);
    if (path === "/full.zip") return serve(response, archive, undefined);
    if (path === "/flat.zip") {
      const bytes = archive.slice();
      bytes[57] = 1;
      return serve(response, bytes, request.headers.range);
    }
    if (path === "/flat") {
      const bytes = archive.slice();
      bytes[57] = 1;
      return serve(response, bytes, request.headers.range);
    }
    if (path === "/corrupt.zip") {
      const bytes = archive.slice();
      bytes[bytes.length - 100] ^= 1;
      return serve(response, bytes, request.headers.range);
    }
    for (const [prefix, files] of directories) {
      if (!path.startsWith(prefix)) continue;
      const bytes = files.get(decodeURIComponent(path.slice(prefix.length)));
      if (bytes) return serve(response, bytes, request.headers.range);
    }
    response.writeHead(404);
    response.end("not found");
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("test server has no TCP address");
  return {
    baseUrl: `http://127.0.0.1:${address.port}`,
    archive,
    entries,
    requests,
    close: () => new Promise((resolve, reject) => server.close((error) => (error ? reject(error) : resolve()))),
  };
}

/**
 * Read the STORE entries by walking local file headers. CoZIP forbids data
 * descriptors, so this tiny test helper does not need a general ZIP parser.
 *
 * @param {Uint8Array} archive
 */
function storedEntries(archive) {
  const view = new DataView(archive.buffer, archive.byteOffset, archive.byteLength);
  const decoder = new TextDecoder();
  /** @type {Map<string, Uint8Array>} */
  const entries = new Map();
  let cursor = 0;
  while (cursor + 30 <= archive.length && view.getUint32(cursor, true) === 0x04034b50) {
    const method = view.getUint16(cursor + 8, true);
    const size = view.getUint32(cursor + 18, true);
    const nameLength = view.getUint16(cursor + 26, true);
    const extraLength = view.getUint16(cursor + 28, true);
    if (method !== 0) throw new Error("test fixture contains a compressed entry");
    const nameStart = cursor + 30;
    const dataStart = nameStart + nameLength + extraLength;
    const name = decoder.decode(archive.subarray(nameStart, nameStart + nameLength));
    entries.set(name, archive.slice(dataStart, dataStart + size));
    cursor = dataStart + size;
  }
  return entries;
}

/** @param {http.ServerResponse} response @param {Uint8Array} bytes @param {string | undefined} range */
function serve(response, bytes, range) {
  const match = range?.match(/^bytes=(\d+)-(\d+)$/);
  if (match) {
    const start = Number(match[1]);
    const end = Math.min(Number(match[2]), bytes.length - 1);
    if (start >= bytes.length || end < start) {
      response.writeHead(416, { "Content-Range": `bytes */${bytes.length}` });
      return response.end();
    }
    response.writeHead(206, {
      "Accept-Ranges": "bytes",
      "Content-Range": `bytes ${start}-${end}/${bytes.length}`,
      "Content-Length": end - start + 1,
    });
    return response.end(bytes.subarray(start, end + 1));
  }
  response.writeHead(200, { "Content-Length": bytes.length });
  response.end(bytes);
}
