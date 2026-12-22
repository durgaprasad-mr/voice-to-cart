import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const web = dirname(fileURLToPath(import.meta.url));
const out = join(web, "../dist/server");
const assets = Object.create(null);
const files = [
  ["/", "index.html", "text/html"],
  ["/styles.css", "styles.css", "text/css"],
  ["/app.js", "app.js", "text/javascript"],
  ["/orders.js", "orders.js", "text/javascript"],
  ["/baseline.json", "baseline.json", "application/json"],
];

for (const [url, file, type] of files) {
  assets[url] = [type + "; charset=utf-8", await readFile(join(web, file), "utf8")];
}

const worker = await readFile(join(web, "worker.mjs"), "utf8");
const orders = assets["/orders.js"][1];
// The bundle inlines orders.js above the worker, so the worker's import
// of it must go. Match the whole import line, whatever names it lists:
// a leftover import redeclares those names and breaks the bundle.
const workerBody = worker.replace(/^import .* from "\.\/orders\.js";\n/m, "");
if (workerBody.includes('from "./orders.js"')) {
  throw new Error("worker.mjs still imports ./orders.js; bundle would not run.");
}
const bundle = [
  orders,
  workerBody,
  "const assets = " + JSON.stringify(assets) + ";",
  "export default makeSite(assets);",
].join("\n");

await mkdir(out, { recursive: true });
await writeFile(join(out, "index.js"), bundle);
