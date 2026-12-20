import { readFileSync, statSync } from "node:fs";

const dist = new URL("../dist/", import.meta.url);
const manifest = JSON.parse(readFileSync(new URL(".vite/manifest.json", dist), "utf8"));
const entryKeys = Object.keys(manifest).filter((key) => manifest[key].isEntry);
if (entryKeys.length === 0) throw new Error("No Vite entry found");

const startup = new Set();
function visit(key) {
  if (startup.has(key)) return;
  const chunk = manifest[key];
  if (!chunk) throw new Error(`Missing manifest entry: ${key}`);
  startup.add(key);
  for (const dependency of chunk.imports ?? []) visit(dependency);
}
for (const key of entryKeys) visit(key);

const plotlyKeys = Object.keys(manifest).filter((key) => key.includes("plotly.js-dist-min") || manifest[key].name === "plotly.min");
if (plotlyKeys.length === 0 || plotlyKeys.some((key) => startup.has(key))) {
  throw new Error("Plotly must be emitted separately from the static startup graph");
}
const files = new Set([...startup].map((key) => manifest[key].file));
const bytes = [...files].filter((file) => file.endsWith(".js"))
  .reduce((total, file) => total + statSync(new URL(file, dist)).size, 0);
const limit = 300 * 1024;
console.log(`Startup JS: ${bytes} bytes (budget: ${limit}); Plotly deferred`);
if (bytes > limit) throw new Error("Startup JavaScript exceeds bundle budget");
