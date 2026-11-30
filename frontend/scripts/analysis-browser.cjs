// Runs inside the paired production Studio harness with an isolated V2 database.
const assert=require("node:assert/strict");
const fs=require("node:fs");
const {join}=require("node:path");

async function qualify({page,button,field,upload,read,root,snap,evidence,py,a}) {
  py("from cp3a_fixtures import generate; from pathlib import Path; import sys; generate(Path(sys.argv[1])/'inputs')");
  const rapid=await upload("rapid.mp4","video"), slow=await upload("slow.mp4","video");
  const pulse=await upload("pulse.wav","music");
  const base=await read(root+"/timeline");
  await button("Analysis").click();
  for(const [asset,role] of [[rapid,"reference"],[slow,"reference"],[a,"source"]]) {
    await field("Analysis role for "+asset.label).selectOption(role);
  }
  await field("Analysis music").selectOption(pulse.id);
  await field("I have rights to analyze these assets").check();
  const creating=page.waitForResponse(r=>r.url()===root+"/analyses"&&r.request().method()==="POST");
  await button("Start analysis").click();
  const resp=await creating;
  assert.equal(resp.status(),202,await resp.text());
  const job=await resp.json();
  await page.getByRole("status").filter({hasText:/Analysis (queued|running)/}).waitFor();
  await snap("analysis-processing",base.revision);
  await page.getByRole("heading",{name:"Measured reference pacing"}).waitFor({timeout:130000});
  await page.getByText("Reference median shot durations differ by at least 2×",{exact:true}).waitFor();
  await page.getByText(/Frames \[0, 6\)/).waitFor();
  const bundle=await read(root+"/analyses/"+job.id+"/bundle");
  const fast=bundle.profile.references.find(r=>r.metadata.id===rapid.id);
  const long=bundle.profile.references.find(r=>r.metadata.id===slow.id);
  assert.deepEqual(fast.pacing.durations,Array(10).fill(6));
  assert.deepEqual(long.pacing.durations,[30,30]);
  assert.deepEqual(bundle.sources.map(s=>s.metadata.id),[a.id]);
  assert.deepEqual(bundle.sources[0].candidates.map(c=>[c.src_in,c.src_out]),[[0,6],[6,12]]);
  assert.ok(Math.abs(bundle.music.tempo_bpm-120)<2);
  fs.writeFileSync(join(evidence,"bundle.json"),JSON.stringify(bundle,null,2)+"\n");
  await snap("analysis-results",base.revision);
  await page.reload();await button("Analysis").click();
  await page.getByRole("heading",{name:"Original footage candidates"}).waitFor();
  assert.deepEqual(await read(root+"/timeline"),base);
  assert.equal((await read(root+"/versions")).items.length,1);
  await snap("analysis-reopened",base.revision);
  return {job:await read(root+"/analyses/"+job.id),bundle_id:bundle.bundle_id,base_revision:base.revision};
}
module.exports={qualify};
