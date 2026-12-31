// Puts the recorded runs and the compiled script into one file, index.html.
import { readFileSync, writeFileSync } from "node:fs";
const read = (name) => readFileSync(new URL(name, import.meta.url), "utf8");
const page = read("template.html")
  .replace("/*RUNS*/", () => read("runs.json").trim().replaceAll("<", "\\u003c"))
  .replace("/*SCRIPT*/", () => read("build/page.js").trim());
writeFileSync(new URL("index.html", import.meta.url), page);
