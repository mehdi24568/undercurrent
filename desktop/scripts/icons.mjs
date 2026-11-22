// Rasterise the brand mark (brand/mark.svg) into desktop icons: PNG sizes, a 1024 master, and a multi-size .ico.
import { Resvg } from "@resvg/resvg-js";
import pngToIco from "png-to-ico";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..", "..");
const svg = readFileSync(join(root, "brand", "mark.svg"), "utf8");
const out = join(here, "..", "build");
mkdirSync(join(out, "icons"), { recursive: true });

const render = (size) => new Resvg(svg, { fitTo: { mode: "width", value: size }, background: "rgba(0,0,0,0)" }).render().asPng();
const sizes = [16, 24, 32, 48, 64, 128, 256, 512, 1024];
const pngs = {};
for (const s of sizes) {
  pngs[s] = render(s);
  writeFileSync(join(out, "icons", `${s}x${s}.png`), pngs[s]);
}
writeFileSync(join(out, "icon.png"), pngs[1024]);
const ico = await pngToIco([16, 24, 32, 48, 64, 128, 256].map((s) => pngs[s]));
writeFileSync(join(out, "icon.ico"), ico);
// web favicon set for the frontend and README
writeFileSync(join(root, "frontend", "public", "icon-192.png"), render(192));
writeFileSync(join(root, "brand", "mark-512.png"), pngs[512]);
console.log("icons written:", sizes.join(", "), "+ icon.ico");
