const assert = require("node:assert/strict");
const fs = require("node:fs");
const {join} = require("node:path");
const {createHash} = require("node:crypto");
const {execFileSync} = require("node:child_process");

async function qualify({page,root,button,field,read,save,snap,render,generated,first,assets,write,evidence,python}) {
  const timeline=()=>read(root+"/timeline");
  const reviews=[];
  const chosen=generated.sequence.find(s=>s.asset_id===assets["tone.mp4"].id&&s.end-s.start>=20);
  const revisions={generated:generated.revision};
  await page.locator('[data-segment="'+chosen.id+'"]').click();
  await button("Editing assistant").click();
  async function propose(instruction, expected=200) {
    await field("Editing instruction").fill(instruction);
    const response=page.waitForResponse(r=>r.url()===root+"/assistant/proposals"&&r.request().method()==="POST");
    await button("Generate proposal").click();
    const res=await response;assert.equal(res.status(),expected,await res.text());
    const draft=await res.json();
    if(expected===200) {
      await page.getByRole("heading",{name:"Review instruction"}).waitFor();
      assert.equal(draft.origin,"deterministic");
      reviews.push(draft);
    }
    return draft;
  }
  async function approve(draft) {
    const res=page.waitForResponse(r=>r.url()===root+"/assistant/proposals/"+draft.proposal_id+"/approve");
    await button("Apply proposal").click();
    const response=await res;assert.equal(response.status(),200,await response.text());
    const doc=await response.json();
    await page.locator(".save-state").filter({hasText:"Saved · r"+doc.revision}).waitFor();
    assert.deepEqual(await timeline(),doc);
    return doc;
  }
  const instruction="Remove five frames from the beginning of this clip";
  let draft=await propose(instruction);
  assert.equal(draft.diff.duration.before,360);assert.equal(draft.diff.duration.after,355);
  assert.deepEqual(Object.keys(draft.diff.source_ranges),[chosen.id]);
  await snap("trim-review",draft.base_revision);
  await button("Reject proposal").click();await page.getByText("Proposal rejected.",{exact:true}).waitFor();
  assert.deepEqual(await timeline(),generated);
  draft=await propose(instruction);
  const trimmed=await approve(draft);revisions.trim=trimmed.revision;
  await page.locator(".music-lane button").click();
  const adjusted=await approve(await propose("Set background music volume to 20%"));
  revisions.music=adjusted.revision;assert.equal(adjusted.music.gain_milli,200);
  await page.locator(".caption-lane button").first().click();
  const captioned=await approve(await propose('Change this caption to "New Collection"'));
  revisions.caption=captioned.revision;
  await propose("Make this cinematic",422);
  await page.getByText(/Choose one change, such as/).waitFor();
  assert.deepEqual(await timeline(),captioned);

  // Make a manual source edit, then request review immediately. The coordinator saves its revision first.
  await page.locator('[data-segment="'+chosen.id+'"]').click();
  const stale=await propose("Mute this clip");
  await field("Clip gain (0–1000)").fill("800");
  await field("Clip gain (0–1000)").press("Tab");
  await page.getByText("The edit or selection changed. Generate a fresh proposal.").waitFor();
  assert.equal(await button("Apply proposal").isDisabled(),true);
  assert.equal(await button("Undo approved change").isDisabled(),true);
  const mute=await propose("Mute this clip");
  assert.ok(mute.base_revision>stale.base_revision);
  const manual=await timeline();revisions.manual=manual.revision;
  assert.equal(mute.base_revision,manual.revision);
  assert.equal(manual.sequence.find(s=>s.id===chosen.id).audio.gain_milli,800);
  const muted=await approve(mute);revisions.mute=muted.revision;
  await button("Undo approved change").click();
  await page.getByText(/Restored revision .* as revision/).waitFor();
  const restored=await timeline();revisions.undo=restored.revision;
  assert.deepEqual(restored.sequence,manual.sequence);assert.deepEqual(restored.captions,manual.captions);
  assert.equal(await button("Undo").isEnabled(),true); // manual gain history is available again
  const final=await approve(await propose("Mute this clip"));revisions.final=final.revision;
  await snap("approved-final",final.revision);
  await save();await page.reload();await page.locator(".save-state").filter({hasText:"Saved · r"+final.revision}).waitFor();
  assert.deepEqual(await timeline(),final);
  assert.deepEqual(final.music,{...generated.music,gain_milli:200});
  assert.deepEqual(final.captions,[{...generated.captions[0],text:"New Collection"}]);
  assert.deepEqual(final.sequence.map(s=>s.id),generated.sequence.map(s=>s.id));
  for(const [i,s] of final.sequence.entries()) {
    const old=generated.sequence[i];
    assert.deepEqual([s.asset_id,s.src_in,s.src_out],[old.asset_id,old.src_in+(s.id===chosen.id?5:0),old.src_out]);
    assert.deepEqual(s.audio,s.id===chosen.id?{gain_milli:800,mute:true}:old.audio);
  }
  const second=await render(final);
  assert.equal(second.measured.frames,355);
  assert.ok(second.measured.caption_width>first.measured.caption_width+50);
  const gainRatio=second.measured.bed_240hz[0]/first.measured.bed_240hz[0];
  assert.ok(Math.abs(gainRatio-2/3)<0.06, String(gainRatio));
  function barcodes(revision) {
    return JSON.parse(execFileSync(python,["scripts/assistant_output_check.py",join(evidence,"revision-"+revision+".mp4"),
      join(evidence,"timeline-"+revision+".json")],{encoding:"utf8"}));
  }
  assert.deepEqual(await read(root+"/versions/"+muted.revision),muted);
  assert.deepEqual(await read(root+"/versions/2"),generated);
  const historical=await page.request.get(root+"/renders/"+first.id+"/content");assert.equal(historical.status(),200);
  assert.equal(createHash("sha256").update(await historical.body()).digest("hex"),first.sha256);
  // Play the exported bytes through a native Chromium video element using the protected content URL.
  const played=await page.evaluate(async url=>{
    const video=document.createElement("video");video.muted=true;video.src=url;
    document.body.append(video);
    try {
      await video.play();
      const start=performance.now();
      while(video.currentTime<0.2 && performance.now()-start<5000)await new Promise(ok=>setTimeout(ok,40));
      return {seconds:video.currentTime,width:video.videoWidth,height:video.videoHeight};
    } finally {video.pause();video.remove();}
  },root+"/renders/"+second.id+"/content");
  assert.ok(played.seconds>=0.2);assert.deepEqual([played.width,played.height],[720,1280]);
  write("assistant-proposals",reviews);
  return {second,selected:chosen.id,revisions,played,music_gain_ratio:gainRatio,
    frame_numbers:[barcodes(generated.revision),barcodes(final.revision)]};
}
module.exports={qualify};
