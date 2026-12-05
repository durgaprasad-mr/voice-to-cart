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
const bundle = [
  orders,
  worker.replace('import { cartSchema, validateCart } from "./orders.js";\n', ""),
  "const assets = " + JSON.stringify(assets) + ";",
  "export default makeSite(assets);",
].join("\n");

await mkdir(out, { recursive: true });
await writeFile(join(out, "index.js"), bundle);
