import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { test } from "node:test";
import { apply, duration, EditHistory, manual, sourceFrame, activeSegment, reconcile, validate } from "../src/editor/commands.ts";

const golden = JSON.parse(readFileSync(new URL("../../contracts/timeline-v1/golden.json", import.meta.url)));
const [a,b] = golden.assets;
const short = {...a, id:"short", has_audio:false, frame_count:2};
const music = {...a, id:"music", kind:"music", width:null, height:null, frame_count:15};
const base = {...golden, sequence:[], captions:[], assets:[]};
const add = (doc,asset,id,first,last,at=doc.sequence.length) => apply(doc,{type:"add",asset,id,first,last,at}).doc;
const two = () => add(add(base,a,"a",0,6),b,"b",15,45);
const edit = (doc,cmd) => apply(doc,cmd).doc;
const range = doc => doc.sequence.map(s=>[s.src_in,s.src_out,s.start,s.end]);
const caption = {id:"caption",text:"Cafe\u0301",start:4,end:10,x:500,y:750,font_id:"demo-bold",size_px:48,origin:"manual"};
const trim = (doc,first,last,id="a") => edit(doc,{type:"trim",id,first,last});

test("add to empty",()=>assert.deepEqual(range(add(base,a,"a",0,6)),[[0,6,0,6]]));
test("add multiple sources and insert at a chosen boundary",()=>assert.deepEqual(add(two(),a,"c",0,3,1).sequence.map(s=>s.id),["a","c","b"]));
test("trim source head",()=>assert.deepEqual(range(trim(two(),2,6)),[[2,6,0,4],[15,45,4,34]]));
test("trim source tail",()=>assert.deepEqual(range(trim(two(),0,4)),[[0,4,0,4],[15,45,4,34]]));
test("split converts project frame to source frame",()=>{
  const result=edit(two(),{type:"split",id:"b",frame:16,newId:"c"});
  assert.deepEqual(range(result),[[0,6,0,6],[15,25,6,16],[25,45,16,36]]);
  assert.equal(sourceFrame(activeSegment(result,16),16),25);
});
test("reject boundary split",()=>assert.throws(()=>edit(two(),{type:"split",id:"b",frame:6,newId:"c"}),/Split frame/));
test("reorder recomputes order and prefix",()=>assert.deepEqual(range(edit(two(),{type:"move",id:"b",to:0})),[[15,45,0,30],[0,6,30,36]]));
test("delete and ripple",()=>assert.deepEqual(range(edit(two(),{type:"delete",id:"a"})),[[15,45,0,30]]));
test("delete final segment",()=>assert.equal(duration(edit(add(base,a,"a",0,6),{type:"delete",id:"a"})),0));
test("replace preserves length and ID",()=>{
  const [s]=edit(two(),{type:"replace",id:"a",asset:b,first:8}).sequence;
  assert.deepEqual([s.id,s.asset_id,s.src_in,s.src_out],["a",b.id,8,14]);
});
test("insufficient replacement rejected",()=>assert.throws(()=>edit(two(),{type:"replace",id:"a",asset:short,first:0}),/too short/));
test("undo",()=>{const h=new EditHistory();h.push(base);assert.equal(h.step(two(),false),base)});
test("redo",()=>{const h=new EditHistory(), next=two();h.push(base);h.step(next,false);assert.equal(h.step(base,true),next)});
test("new edit clears redo and limits undo depth",()=>{
  const h=new EditHistory();h.push(base);h.step(two(),false);h.push(base);
  assert.equal(h.step(base,true),undefined);
  for(let i=0;i<55;i++)h.push(base);
  assert.equal(h.past.length,50);
});
test("invalid edits leave the input and history untouched",()=>{
  const original=two(), snapshot=structuredClone(original);
  for(const out of [0,7,1.5,NaN])assert.throws(()=>trim(original,0,out),/Source out/);
  assert.deepEqual(original,snapshot);
});
test("900-frame maximum and exact boundary",()=>{
  const long={...a,frame_count:901};
  assert.equal(duration(add(base,long,"a",0,900)),900);
  assert.throws(()=>add(base,long,"a",0,901),/900 frames/);
});
test("correct frame-prefix, half-open interval and source mapping",()=>{
  const doc=two();
  assert.equal(activeSegment(doc,5)?.id,"a");
  assert.equal(activeSegment(doc,6)?.id,"b");
  assert.equal(activeSegment(doc,36),undefined);
  assert.equal(sourceFrame(activeSegment(doc,6),6),15);
});
test("caption timing, spacing, size and NFC",()=>{
  const doc=edit(two(),{type:"caption",value:caption});
  assert.equal(doc.captions[0].text,"Café");
  assert.throws(()=>edit(doc,{type:"caption",value:{...caption,id:"second",start:5}}),/overlap/);
  assert.throws(()=>edit(doc,{type:"caption",value:{...caption,end:37}}),/Caption end/);
  assert.throws(()=>edit(doc,{type:"caption",value:{...caption,size_px:11}}),/Font size/);
});
test("caption clipping warns without shifting absolute start",()=>{
  const original=edit(two(),{type:"caption",value:caption});
  const {doc,warning}=apply(original,{type:"delete",id:"b"});
  assert.deepEqual(doc.captions.map(c=>[c.start,c.end]),[[4,6]]);
  assert.match(warning,/clipped/);
});
test("undo restores removed cues and audio",()=>{
  const original=edit(two(),{type:"caption",value:{...caption,start:7}});
  const h=new EditHistory();h.push(original);
  const next=edit(original,{type:"delete",id:"b"});
  assert.equal(next.captions.length,0);
  assert.deepEqual(h.step(next,false),original);
});
test("linked audio controls reject silent assets and invalid gain",()=>{
  const value={mute:true,gain_milli:500};
  assert.deepEqual(edit(two(),{type:"audio",id:"a",value}).sequence[0].audio,value);
  assert.throws(()=>edit(add(base,short,"s",0,2),{type:"audio",id:"s",value}),/no source audio/);
  assert.throws(()=>edit(two(),{type:"audio",id:"a",value:{...value,gain_milli:1001}}),/Gain/);
});
test("one music asset, gain and source offset",()=>{
  const audio={mute:false,gain_milli:240};
  assert.deepEqual(edit(two(),{type:"music",asset:music,first:2,audio}).music,{...audio,asset_id:"music",src_in:2});
  assert.throws(()=>edit(two(),{type:"music",asset:music,first:15,audio}),/Music offset/);
});
test("stable identity and split provenance",()=>{
  const doc=edit(two(),{type:"split",id:"b",frame:17,newId:"c"});
  assert.deepEqual(doc.sequence.map(s=>s.id),["a","b","c"]);
  assert.deepEqual(doc.sequence[2].provenance,manual("c"));
});
test("reconciliation keeps acknowledged metadata and preserves unsaved changes",()=>{
  const initial=two(), local=trim(initial,2,6), server=structuredClone(initial);
  server.revision=13;server.sequence[0].provenance.modified_fields=["audio"];
  const next=reconcile(server,local);
  assert.equal(next.revision,13);
  assert.equal(next.sequence[0].src_in,2);
  assert.deepEqual(next.sequence[0].provenance,server.sequence[0].provenance);
});
test("golden and edited fixtures are accepted without rewriting provenance",()=>{
  validate(golden);
  const modified=JSON.parse(readFileSync(new URL("../../contracts/timeline-v1/modified.json",import.meta.url)));
  validate(modified);
  assert.deepEqual(reconcile(modified,modified),modified);
});
