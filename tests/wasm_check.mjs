// Runs battles with the WebAssembly build and prints, per battle, the SHA-256
// of every recorded frame (tests/test_wasm.py compares with the native build).
// Usage: node tests/wasm_check.mjs cases.json
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import initWasm, { WasmBattle } from "../web/pkg/armies.js";

const wasm = readFileSync(new URL("../web/pkg/armies_bg.wasm", import.meta.url));
await initWasm({ module_or_path: wasm });
const cases = JSON.parse(readFileSync(process.argv[2], "utf8"));
const out = cases.battles.map((c) => {
  const b = new WasmBattle(new Float64Array(cases.rules), new Float64Array(c.blue), new Float64Array(c.red),
    Uint8Array.from(c.grid), cases.w, cases.h);
  const frames = b.run_chunk(1000000, 1);
  b.free();
  return createHash("sha256").update(Buffer.from(frames.buffer, frames.byteOffset, frames.byteLength)).digest("hex");
});
console.log(JSON.stringify(out));
