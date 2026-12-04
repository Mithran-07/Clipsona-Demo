// Private qualification helper for check-render-browser.cjs --commands.
const assert = require("node:assert/strict");
const {randomUUID} = require("node:crypto");
const {execFileSync} = require("node:child_process");

async function commandRevision({page,root,read,saveState,segments,a,b,music,python,env}) {
  const base = await read(root+"/timeline");
  const seed = {contract_version:1,base_revision:1,operation_id:"synthetic-seed",
    commands:[{type:"AddClip",id:"first",asset_id:a.id,at:0,src_in:2,src_out:12}]};
  const code = [
    "import json, sys",
    "from cutback.v2.api import database_path",
    "from cutback.v2.assets.service import Scope",
    "from cutback.v2.edit_transactions import synthetic_first_cut",
    "project, key = sys.argv[1:]",
    "doc = synthetic_first_cut(database_path(), Scope('local','w_demo',project), json.load(sys.stdin), key)",
    "print(json.dumps(doc))",
  ].join("\n");
  const initial = JSON.parse(execFileSync(python,["-c",code,base.project_id,randomUUID()],{env,input:JSON.stringify(seed)}));
  assert.equal(initial.sequence[0].provenance.origin,"deterministic");
  assert.deepEqual(initial.sequence[0].provenance.evidence_ids,[a.id]);
  await page.reload();
  await saveState.filter({hasText:"Saved · r2"}).waitFor();
  const left = initial.sequence[0].id;
  await segments.first().click();
  await page.getByText("deterministic · "+left.slice(0,8),{exact:true}).waitFor();
  const session = await read(new URL("/api/v2/session",root).href);
  const headers = {"Origin":new URL(root).origin,"X-CSRF-Token":session.csrf_token,
    "Idempotency-Key":randomUUID(),"If-Match":'"rev-2"'};
  const body = {contract_version:1,operation_id:"fixture-edit",base_revision:2,commands:[
    {type:"SplitClip",id:left,frame:4,new_id:"tail"},
    {type:"AddClip",id:"middle",at:1,asset_id:b.id,src_in:0,src_out:12},
    {type:"SetClipGain",id:left,gain_milli:500},
    {type:"AddCaption",id:"cue",text:"I",start:2,end:10,x:500,y:750,font_id:"demo-bold",size_px:48},
    {type:"SetMusic",asset_id:music.id,src_in:2,gain_milli:350,mute:false},
  ]};
  async function post(action,data) {
    const response = await page.request.post(root+"/commands/"+action,{headers,data});
    assert.equal(response.status(),200,await response.text());
    return response.json();
  }
  const proposal = await post("preview",body);
  assert.deepEqual(await read(root+"/timeline"),initial);
  assert.equal((await read(root+"/versions")).items.length,2);
  assert.deepEqual(proposal.diff.added_clips,["middle","tail"]);
  assert.deepEqual(proposal.diff.duration,{before:10,after:22});
  const committed = await post("commit",{...body,proposal_ref:proposal.proposal_ref});
  assert.deepEqual(committed,{...proposal.timeline,revision:3,updated_at:committed.updated_at});
  assert.deepEqual(await read(root+"/versions/2"),initial);
  await page.reload();
  await saveState.filter({hasText:"Saved · r3"}).waitFor();
  assert.equal(await segments.count(),3);
  return {baseRevision:base.revision,syntheticRevision:initial.revision,serverClip:left,
    proposalRef:proposal.proposal_ref,approvedRevision:committed.revision,diff:proposal.diff};
}
module.exports = {commandRevision};
