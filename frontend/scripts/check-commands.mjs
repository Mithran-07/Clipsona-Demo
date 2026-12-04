import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {isDeepStrictEqual} from "node:util";
import {registerHooks} from "node:module";
import {test} from "node:test";

const hook = registerHooks({resolve(id,ctx,next) { return next(id === "./commands" ? "./commands.ts" : id,ctx); }});
const {evaluateTransaction,parseTransaction} = await import("../src/editor/transaction.ts");
hook.deregister();
const {envelope,registry,states,cases} = JSON.parse(readFileSync(new URL("../../contracts/edit-commands-v1/cases.json",import.meta.url)));
function timeline(name) {
  const state = states[name];
  return structuredClone({...envelope,...state,assets:state.assets.map(id=>registry.find(a=>a.id===id))});
}
for (const c of cases) test(c.name,()=>{
  const base = timeline(c.initial);
  const tx = {contract_version:1,operation_id:"op",base_revision:1,commands:c.commands,selection:c.selection ?? null};
  if (c.expected === null) assert.throws(()=>evaluateTransaction(base,tx,registry));
  else {
    const result = evaluateTransaction(base,tx,registry);
    assert.deepEqual(result,timeline(c.expected));
    const affected = new Set();
    for (const lane of ["sequence","captions"]) {
      for (const item of [...base[lane],...result[lane]]) {
        if (!isDeepStrictEqual(base[lane].find(i=>i.id===item.id),result[lane].find(i=>i.id===item.id))) affected.add(item.id);
      }
    }
    if (!isDeepStrictEqual(base.music,result.music)) affected.add("music");
    assert.deepEqual([...affected].sort(),c.affected);
  }
  assert.deepEqual(base,timeline(c.initial));
});
test("envelope validation",()=>{
  const packet={contract_version:1,operation_id:"op",base_revision:1,commands:[{type:"RemoveMusic"}]};
  for(const extra of [{actor:"local"},{contract_version:true},{operation_id:"/"},{base_revision:"1"},
    {commands:[]},{commands:Array(65).fill(packet.commands[0])},{proposal_ref:"fake"},{selection:{kind:"music",id:"oops"}}]) {
    assert.throws(()=>parseTransaction({...packet,...extra}));
  }
});
