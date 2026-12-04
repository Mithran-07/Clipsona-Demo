// Type-check the actual wire literals, then execute a typed consumer and return the wire bytes.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { execFileSync } from "node:child_process";
import { roundTrip } from "./roundtrip.ts";

const root = new URL("../../", import.meta.url);
const fixture = name => JSON.parse(readFileSync(new URL("contracts/timeline-v1/" + name, root), "utf8"));
const docs = ["golden.json", "modified.json"].map(fixture);
const dir = mkdtempSync(join(tmpdir(), "cutback-contract-"));
try {
  const types = fileURLToPath(new URL("frontend/src/timelineV1", root));
  const input = join(dir, "fixture.ts");
  const source = "import type {TimelineV1} from " + JSON.stringify(types) + ";\n" +
    docs.map(d => "(" + JSON.stringify(d) + " satisfies TimelineV1);").join("\n");
  writeFileSync(input, source);
  const tsc = fileURLToPath(new URL("frontend/node_modules/.bin/tsc", root));
  execFileSync(tsc, ["--ignoreConfig", "--noEmit", "--strict", "--skipLibCheck", "--module", "esnext",
    "--moduleResolution", "bundler", input, fileURLToPath(new URL("./roundtrip.ts", import.meta.url))],
    {stdio: ["ignore","inherit","inherit"]});
} finally {
  rmSync(dir, {recursive:true, force:true});
}
const result = docs.map(d => JSON.parse(roundTrip(d)));
assert.deepEqual(result, docs);
const bad = structuredClone(docs[0]);
bad.sequence[0].src_out = 15;
assert.throws(() => roundTrip(bad), /invalid source range/);
console.log(JSON.stringify(result));
