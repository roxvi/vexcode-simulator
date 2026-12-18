import { readFileSync, writeFileSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

const local = (name) => new URL(name, import.meta.url);
const packed = (name) => gzipSync(readFileSync(local(name)), { level: 6 }).toString("base64");
async function bundle(name) {
  const compiled = await build({
    entryPoints: [fileURLToPath(local(name))], bundle: true, format: "iife",
    platform: "browser", minify: true, write: false, legalComments: "inline", logLevel: "warning",
  });
  return compiled.outputFiles[0].text.replaceAll("</script", "<\\/script");
}
const [ui, engine] = await Promise.all([bundle("workbench.mjs"), bundle("worker.mjs")]);
const html = readFileSync(local("workbench.html"), "utf8")
  .replace("/* STYLES */", () => readFileSync(local("workbench.css"), "utf8"))
  .replace("/* GEOMETRY */", () => packed("model.json"))
  .replace("/* RETROFIT */", () => packed("retrofit.json"))
  .replace("/* REPLAY */", () => packed("brain-replay.json"))
  .replace("/* DIAGRAM */", () => packed("path-map.html"))
  .replace("/* REPORT */", () => packed("report.md"))
  .replace("/* ENGINE */", () => engine)
  .replace("/* BUNDLE */", () => ui);
writeFileSync(local("../Marble_Sorter_Simulator.html"), html);
console.log("Offline Marble_Sorter_Simulator.html · " + (html.length / 1e6).toFixed(1) + " MB");
