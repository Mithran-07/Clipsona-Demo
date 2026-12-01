const assert=require("node:assert/strict");
const fs=require("node:fs");
const {join}=require("node:path");
const {createHash}=require("node:crypto");
const {execFileSync}=require("node:child_process");

async function qualify({page,button,field,upload,read,save,snap,evidence,py,python,root,assistant=false}) {
  const write=(name,data)=>{const path=join(evidence,name+".json");fs.writeFileSync(path,JSON.stringify(data,null,2));return path};
  const evaluate=(mode,a,b)=>JSON.parse(execFileSync(python,["scripts/first_cut_evaluation.py",mode,a,b],{encoding:"utf8"}));
  const balanced=process.argv.includes("--balanced");
  let reviewed;
  const profiling=process.env.CP4A_PROFILE==="1";
  const workerMs=job=>Date.parse(job.finished_at)-Date.parse(job.started_at);
  const timing={uploads:[],renders:[]};
  py("from cp3b_fixtures import generate;from pathlib import Path;import sys;generate(Path(sys.argv[1])/'inputs', frame_markers="+(assistant?"True":"False")+")");
  const assets={};
  for(const name of ["rapid.mp4","slow.mp4","tone.mp4","quiet.mp4","pulse.wav"]){
    const start=performance.now();
    assets[name]=await upload(name,name.endsWith(".wav")?"music":"video");
    timing.uploads.push({name,register_ms:performance.now()-start});
  }
  await button("Analysis").click();
  for(const [name,role] of [["rapid.mp4","reference"],["slow.mp4","reference"],["tone.mp4","source"],["quiet.mp4","source"]]){
    await field("Analysis role for "+name).selectOption(role);
  }
  await field("Analysis music").selectOption(assets["pulse.wav"].id);
  await field("I have rights to analyze these assets").check();
  const analysisStart=performance.now();
  await button("Start analysis").click();
  await page.getByText("Reference median shot durations differ by at least 2×",{exact:true}).waitFor({timeout:130000});
  timing.analysis_ui_ms=performance.now()-analysisStart;
  assert.equal(await button("Generate first cut").isEnabled(),false);
  const job=(await read(root+"/analyses")).items[0];
  timing.analysis_worker_ms=workerMs(job);
  const bundle=await read(root+"/analyses/"+job.id+"/bundle");
  const input=write("bundle",bundle);
  await field("Opening caption").fill("I");
  await field("Creative brief (for review)").fill("Open with a dramatic reveal");
  await field("Include analyzed music").check();
  await field("Align nearby cuts to detected pulses").check();
  async function propose(ref){
    await field("Reference pacing").selectOption(assets[ref+".mp4"].id);
    const posted=page.waitForResponse(r=>r.url()===root+"/first-cuts"&&r.request().method()==="POST");
    const start=performance.now();
    await button("Generate first cut").click();
    const r=await posted;assert.equal(r.status(),200,await r.text());
    const ms=performance.now()-start;
    const draft=await r.json();reviewed=draft;
    assert.equal(draft.preferences.creative_brief,"Open with a dramatic reveal");
    await page.getByText("Free-text brief retained for review. Only structured editing preferences were applied.",{exact:true}).waitFor();
    assert.equal((await read(root+"/timeline")).revision,1);
    await page.getByText("Decision evidence",{exact:true}).first().click();
    await snap("proposal-"+ref,1);
    return {...evaluate("metrics",input,write("proposal-"+ref,draft)),roundtrip_ms:ms,proposal_id:draft.proposal_id};
  }
  const rapid=await propose("rapid"),slow=await propose("slow");
  assert.ok(rapid.shots>slow.shots*2);
  assert.equal(rapid.actual,360);assert.equal(slow.actual,360);
  if(balanced){
    const rejected=page.waitForResponse(r=>r.request().method()==="DELETE"&&r.url().endsWith("/"+reviewed.proposal_id));
    await button("Reject first cut").click();assert.equal((await rejected).status(),200);
    assert.equal((await read(root+"/timeline")).revision,1);
    await field("Editing pace").selectOption("faster");
    await field("Prefer longer holds").check();
    await field("Preferred hold (frames)").fill("40");
    await field("Align nearby cuts to detected pulses").uncheck();
    const chosen=await propose("rapid");
    assert.equal(chosen.shots,9);assert.equal(chosen.median_frames,40);
    assert.equal(reviewed.preferences.preferred_hold_frames,40);
    await page.getByText(/Preferred hold: 40 frames/).waitFor();
    write("balanced-review",reviewed);
  }
  if(process.argv.includes("--audio-aware")){
    await field("Prefer longer holds").check();
    await field("Preferred hold (frames)").fill("27");
    await propose("rapid");
    // The authored 240 Hz bursts start at 0.25 s, then every half second.
    // A 27-frame cadence can reach every second burst during the four-second bed.
    assert.deepEqual(reviewed.decisions.filter(s=>s.end<120).map(s=>s.end),[23,53,83,113]);
    await page.getByText("4 of 4 active-music cuts within two frames of a detected pulse.").waitFor();
    write("audio-aware-review",reviewed);
  }
  const publishing=page.waitForResponse(r=>r.url().endsWith("/approve")&&r.request().method()==="POST");
  const approvalStart=performance.now();
  await button("Approve first cut").click();const pub=await publishing;assert.equal(pub.status(),200,await pub.text());
  await page.locator(".save-state").filter({hasText:"Saved · r2"}).waitFor();
  const generated=await read(root+"/timeline");
  assert.equal(generated.sequence.length,reviewed.decisions.length);
  const geometry=s=>[s.asset_id,s.src_in,s.src_out,s.start,s.end,s.audio];
  assert.deepEqual(generated.sequence.map(geometry),reviewed.decisions.map(geometry));
  assert.deepEqual(generated.music,reviewed.music);
  assert.ok(generated.sequence.every(s=>s.provenance.origin==="heuristic"));
  if(profiling){
    await page.waitForFunction(()=>document.querySelector(".screen.program video")?.readyState>=2,null,{timeout:15000});
    timing.approval_to_program_ready_ms=performance.now()-approvalStart;
    timing.browser_animation_intervals_ms=await page.evaluate(()=>new Promise(resolve=>{
      const intervals=[];
      let previous;
      function sample(now){
        if(previous!==undefined)intervals.push(now-previous);
        previous=now;
        if(intervals.length===20)resolve(intervals);
        else requestAnimationFrame(sample);
      }
      requestAnimationFrame(sample);
    }));
  }
  async function render(doc){
    const start=performance.now();
    const creating=page.waitForResponse(r=>r.url()===root+"/renders"&&r.request().method()==="POST");
    await button("Export MP4").click();const job=await (await creating).json();assert.equal(job.revision,doc.revision);
    const link=page.getByRole("link",{name:"Download MP4"}).and(page.locator('a[href*="/'+job.id+'/content"]'));
    try{await link.waitFor({timeout:180000})}
    catch(error){
      write("download-timeout-"+doc.revision,{job:await read(root+"/renders/"+job.id).catch(String),
        alerts:await page.getByRole("alert").allTextContents(),links:await page.getByRole("link").allTextContents()});
      throw error;
    }
    const readyMs=performance.now()-start;
    const pending=page.waitForEvent("download");await link.click();const item=await pending;
    const file=join(evidence,"revision-"+doc.revision+".mp4");await item.saveAs(file);
    const status=await read(root+"/renders/"+job.id);const digest=createHash("sha256").update(fs.readFileSync(file)).digest("hex");
    timing.renders.push({revision:doc.revision,download_ready_ms:readyMs,worker_ms:workerMs(status)});
    assert.equal(status.output.sha256,digest);
    const measured=evaluate("decode",file,write("timeline-"+doc.revision,doc));
    await snap("export-"+doc.revision,doc.revision);
    await button("Exports").click();return {revision:doc.revision,id:job.id,sha256:digest,measured};
  }
  const first=await render(generated);
  if(assistant) {
    const edits=await require("./assistant-browser.cjs").qualify({page,root,button,field,read,save,snap,render,
      generated,first,assets,write,evidence,python});
    if(profiling)write("cp4a-stage-timing",timing);
    return {rapid,slow,first,...edits};
  }
  const selected=generated.sequence.find(s=>s.asset_id===assets["tone.mp4"].id && s.end-s.start>=8);
  await page.locator('[data-segment="'+selected.id+'"]').click();
  await field("Clip in").fill(String(selected.src_in+2));await button("Apply trim").click();
  await field("Mute clip").check();
  await button("Caption").click();
  await field("Caption cue").selectOption(generated.captions[0].id);
  await field("Caption text").fill("WIDE TEXT");await button("Update caption").click();
  const edited=await save();
  assert.ok(edited.revision>2);assert.equal(edited.sequence.at(-1).end,358);
  await page.reload();await page.locator(".save-state").filter({hasText:"Saved · r"+edited.revision}).waitFor();
  assert.deepEqual(await read(root+"/timeline"),edited);
  const second=await render(edited);
  assert.ok(second.measured.caption_width>first.measured.caption_width+50);
  assert.deepEqual(await read(root+"/versions/2"),generated);
  assert.equal(createHash("sha256").update(await (await page.request.get(root+"/renders/"+first.id+"/content")).body()).digest("hex"),first.sha256);
  if(profiling)write("cp4a-stage-timing",timing);
  return {rapid,slow,first,second};
}
module.exports={qualify};
