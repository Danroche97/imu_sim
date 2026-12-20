// Replace arithmatex placeholders in HTML files with KaTeX-rendered HTML (build-time, no client JS).
//   node tools/render_math.mjs file1.html [file2.html ...]
import fs from "node:fs";
import katex from "katex";

const unescape = (s) => s.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
const render = (tex, display) => katex.renderToString(unescape(tex), { displayMode: display, throwOnError: false, strict: "ignore", output: "html" });

for (const f of process.argv.slice(2)) {
  let html = fs.readFileSync(f, "utf8");
  let n = 0;
  html = html.replace(/<div class="arithmatex">\s*\\\[([\s\S]*?)\\\]\s*<\/div>/g, (_, t) => (n++, `<div class="math-display">${render(t, true)}</div>`));
  html = html.replace(/<span class="arithmatex">\\\(([\s\S]*?)\\\)<\/span>/g, (_, t) => (n++, render(t, false)));
  fs.writeFileSync(f, html);
  console.log(`${f}: ${n} formulas`);
}
