const assert = require("node:assert/strict");
const { execFileSync, spawn } = require("node:child_process");
const { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } = require("node:fs");
const { once } = require("node:events");
const { createServer } = require("node:net");
const { tmpdir } = require("node:os");
const { join, resolve } = require("node:path");
const { chromium } = require("playwright");

const dir = mkdtempSync(join(tmpdir(), "cutback-editor-"));
const evidence = process.env.CP1A_EVIDENCE ? resolve(process.env.CP1A_EVIDENCE) : null;
const env = {...process.env, PYTHONPATH:resolve("backend") + ":" + resolve("scripts"),
  CUTBACK_V2_DB:join(dir,"editor.sqlite"), XDG_CONFIG_HOME:join(dir,"config"), XDG_CACHE_HOME:join(dir,"cache")};
const python = resolve(".venv/bin/python");
const origin = "http://127.0.0.1:5173";
const py = code => execFileSync(python, ["-c", code, dir], {env, encoding:"utf8"}).trim();
const api = () => spawn(python, ["-m","uvicorn","cutback.v2.api:create_app","--factory","--no-proxy-headers",
  "--host","127.0.0.1","--port","8000"], {env,stdio:"ignore"});
async function stop(proc) {
  if (!proc || proc.exitCode !== null || proc.signalCode) return;
  const done = once(proc,"exit");
  proc.kill("SIGTERM");
  await done;
}
async function free(port) {
  const server = createServer();
  await new Promise((ok,fail)=>server.once("error",fail).listen(port,"127.0.0.1",ok));
  await new Promise(ok=>server.close(ok));
}
async function ready(proc,url,status) {
  for(let attempt=0;attempt<120;attempt++){
    if(proc.exitCode!==null)throw new Error("Local server exited");
    try {if((await fetch(url)).status===status)return} catch {}
    await new Promise(ok=>setTimeout(ok,100));
  }
  throw new Error("Startup timed out for "+url);
}
const deferred = () => {
  let release;
  const promise = new Promise(ok=>{release=ok});
  return {promise,release};
};

async function qualify(page, restart) {
  const artifacts = [];
  const button = name => page.getByRole("button",{name,exact:true});
  const field = name => page.getByLabel(name, {exact: !["Workspace","Media kind","Music asset"].includes(name)});
  const segments = page.locator(".video-lane [data-segment]");
  const status = page.locator(".save-state");
  const clip = index => segments.nth(index);
  const go = frame => field("Playhead frame").fill(String(frame));
  const program = page.locator(".program video");
  const waitClips = count => page.waitForFunction(n=>document.querySelectorAll("[data-segment]").length===n,count);
  const waitStatus = pattern => status.filter({hasText:pattern}).waitFor();
  const pairingCode = () => py("from cutback.v2 import store; from cutback.v2.api import database_path; print(store.pairing_code(database_path()))");

  await page.goto(origin+"/editor.html");
  await field("Pairing code").fill(pairingCode());
  await button("Pair browser").click();
  await field("Workspace").waitFor();
  await field("Project name").fill("CP1-A verification");
  await button("Create manual project").click();
  await waitStatus(/^Saved · r1$/);
  const project = new URLSearchParams(new URL(page.url()).hash.slice(1)).get("project");
  const root = "/api/v2/workspaces/w_demo/projects/"+project;
  const timeline = root+"/timeline";
  async function read(path = timeline) {
    const response = await page.request.get(origin+path);
    assert.equal(response.status(),200);
    return response.json();
  }
  async function remoteGain(base, gain) {
    const auth = await page.request.get(origin+"/api/v2/session");
    assert.equal(auth.status(),200);
    const session = await auth.json();
    const response = await page.request.put(origin+timeline,{
      headers:{"Origin":origin,"If-Match":'"rev-'+base.revision+'"',
        "Idempotency-Key":crypto.randomUUID(),"X-CSRF-Token":session.csrf_token},
      data:{...base,music:{...base.music,gain_milli:gain}}
    });
    assert.equal(response.status(),200,await response.text());
    return response.json();
  }
  async function saved() {
    if(await button("Save now").isEnabled())await button("Save now").click();
    await waitStatus(/^Saved · r[0-9]+$/);
    const doc = await read();
    assert.equal(await status.textContent(),"Saved · r"+doc.revision);
    return doc;
  }
  async function screenshot(name, state) {
    if(!evidence)return;
    const {revision} = await read();
    const file = name+"-r"+revision+".png";
    await page.screenshot({path:join(evidence,file),fullPage:true});
    artifacts.push({file, project, head:revision, state});
  }
  async function upload(file,label,kind,mime) {
    await field("Media file").setInputFiles({name:label,mimeType:mime,buffer:readFileSync(join(dir,"inputs",file))});
    await field("Media kind").selectOption(kind);
    await field("I have rights to use this file").check();
    const response = page.waitForResponse(r=>r.url()===origin+root+"/assets" && r.request().method()==="POST");
    await button("Upload asset").click();
    const result = await response;
    assert.equal(result.status(),201,await result.text());
    const {asset}=await result.json();
    await page.locator('[data-asset="'+asset.id+'"]').waitFor();
    return asset;
  }
  async function choose(asset) { await page.locator('[data-asset="'+asset.id+'"]').click() }
  async function rgb(marker, sourceFrame) {
    await page.waitForFunction(({marker,sourceFrame})=>{
      const v = document.querySelector(".program video");
      if(!v || v.seeking || v.readyState<2 || Math.abs(v.currentTime-sourceFrame/30)>0.012)return false;
      const c=document.createElement("canvas");
      c.width=v.videoWidth; c.height=v.videoHeight;
      const context=c.getContext("2d");
      context.drawImage(v,0,0);
      const pixel=context.getImageData(c.width>>1,c.height>>1,1,1).data;
      return pixel[marker]>210 && [0,1,2].every(i=>i===marker || pixel[i]<60);
    },{marker,sourceFrame});
  }

  const a = await upload("a.mp4","take.mp4","video","video/mp4");
  const b = await upload("b.mp4","take.mp4","video","video/mp4");
  const music = await upload("music.wav","tone.wav","music","audio/wav");
  assert.notEqual(a.id,b.id);
  assert.equal(a.label,b.label);
  await choose(a);
  const source = page.locator(".source video");
  await source.evaluate(async v=>{
    await v.play();
    if(v.currentTime===0) await new Promise(ok=>v.addEventListener("timeupdate",ok,{once:true}));
    assertCurrent(v.currentTime);
    v.pause();
    function assertCurrent(n){if(!(n>0))throw new Error("Source play clock did not advance")}
  });
  await field("Source frame").fill("8");
  await page.waitForFunction(()=>{const v=document.querySelector(".source video");return !v.seeking && Math.abs(v.currentTime-8/30)<.01});
  await screenshot("01-source-preview","Registered library and source A at frame 8");
  await button("Add to sequence").click();
  await choose(b);
  await button("Add to sequence").click();
  await waitClips(2);
  let doc = await saved();
  assert.deepEqual(doc.sequence.map(s=>s.asset_id),[a.id,b.id]);
  await go(3); await rgb(0,3);
  await go(8); await rgb(2,8);
  await go(18); await rgb(1,6);
  await screenshot("02-assembled","Two source IDs, program playhead on green source B");

  await clip(0).click();
  await field("Clip in").fill("13");
  await button("Apply trim").click();
  await page.getByRole("alert").filter({hasText:"Source in must"}).waitFor();
  await screenshot("03-invalid-trim","Rejected out-of-bounds source in");
  await field("Clip in").fill("6");
  await button("Apply trim").click();
  await go(2); await rgb(2,8);
  doc = await saved();
  assert.deepEqual(doc.sequence.map(s=>[s.src_in,s.start,s.end]),[[6,0,6],[0,6,18]]);
  assert.deepEqual(doc.sequence[0].provenance.modified_fields,["src_in"]);
  await screenshot("04-trim","Trimmed source A starts on blue, project frame 2 shows source frame 8");
  await go(3);
  await button("Split at playhead").click();
  await waitClips(3);
  doc = await saved();
  assert.equal(doc.sequence[1].src_in,9);
  assert.equal(doc.sequence[1].provenance.decision_id,doc.sequence[1].id);
  await screenshot("05-split","Three segments after splitting source A at project frame 3");
  await clip(2).click();
  assert.equal(await field("Mute clip").isDisabled(),true);
  await button("Move earlier").click();
  doc = await saved();
  assert.deepEqual(doc.sequence.map(s=>s.asset_id),[a.id,b.id,a.id]);
  await go(6); await rgb(1,3);
  await screenshot("06-reordered","Silent source B sits between portions of source A");
  await button("Undo").click();
  await go(6); await rgb(1,0);
  doc = await saved();
  assert.deepEqual(doc.sequence.map(s=>s.asset_id),[a.id,a.id,b.id]);
  await screenshot("07-undo","Undo places B after both portions of A");
  await button("Redo").click();
  await go(6); await rgb(1,3);
  doc = await saved();
  assert.deepEqual(doc.sequence.map(s=>s.asset_id),[a.id,b.id,a.id]);
  await screenshot("08-redo","Redo places B between portions of A");
  console.log("Add, marker seeks, trim, split, reorder, undo and redo passed");

  await clip(0).click();
  await field("Clip gain (0–1000)").fill("500");
  await field("Mute clip").check();
  await page.waitForFunction(()=>{const v=document.querySelector(".program video");return v.muted && v.volume===0.5});
  await field("Mute clip").uncheck();
  await button("Caption").click();
  await field("Caption text").fill("Blue interval");
  await field("End frame").fill("10");
  await button("Add caption").click();
  await field("Caption text").fill("Blue to green");
  await button("Update caption").click();
  await page.locator(".program .cue").filter({hasText:"Blue to green"}).waitFor();
  await button("Music").click();
  await field("Music asset").selectOption(music.id);
  await field("Music offset (frames)").fill("2");
  await field("Music gain (0–1000)").fill("350");
  await field("Mute music").check();
  await field("Mute music").uncheck();
  doc = await saved();
  assert.deepEqual(doc.music,{asset_id:music.id,src_in:2,gain_milli:350,mute:false});
  assert.deepEqual(doc.sequence[0].audio,{gain_milli:500,mute:false});
  await go(0);
  await program.evaluate(v=>v.addEventListener("play",()=>{window.cp1aPlayed=true},{once:true}));
  await button("Play program").evaluate(control=>{
    const music = document.querySelector(".monitor audio:not([controls])");
    control.addEventListener("click", ()=>{
      const context = new AudioContext();
      const analyser = context.createAnalyser();
      const source = context.createMediaElementSource(music);
      source.connect(analyser);
      analyser.connect(context.destination);
      const samples = new Float32Array(analyser.fftSize);
      const start = performance.now();
      window.cp1aAudio = {peak:0, first:null};
      function measure() {
        if (!music.paused && window.cp1aAudio.first === null) window.cp1aAudio.first=music.currentTime;
        analyser.getFloatTimeDomainData(samples);
        for (const sample of samples) window.cp1aAudio.peak=Math.max(window.cp1aAudio.peak, Math.abs(sample));
        if (performance.now()-start<1000) requestAnimationFrame(measure);
        else void context.close();
      }
      void context.resume();
      requestAnimationFrame(measure);
    }, {once:true});
  });
  await button("Play program").click();
  await page.waitForFunction(()=>window.cp1aPlayed && document.querySelector(".program video").currentTime>0);
  await page.waitForFunction(asset=>document.querySelector(".program video").src.includes(asset),b.id);
  await waitStatus(/^Saved/);
  await button("Play program").waitFor();
  assert.equal(await field("Playhead frame").inputValue(),String(doc.sequence.at(-1).end-1));
  const measured = await page.evaluate(()=>window.cp1aAudio);
  assert.ok(measured.peak>0.004 && measured.first>=0.05, JSON.stringify(measured));
  console.log("Native music signal peak", measured.peak.toFixed(4), "first playback time", measured.first.toFixed(4), "s");
  await go(1);
  await screenshot("09-saved-caption-audio","Saved caption, edited clip gain and music configuration");
  const persisted = doc;
  await page.reload();
  await waitStatus(new RegExp("Saved · r"+persisted.revision+"$"));
  await waitClips(3);
  assert.deepEqual(await read(),persisted);
  await restart();
  await page.reload();
  await waitStatus(new RegExp("Saved · r"+persisted.revision+"$"));
  await go(1); await rgb(2,7);
  assert.deepEqual(await read(),persisted);
  await screenshot("10-reopened","Same canonical document and proxy after Uvicorn restart");
  await page.setViewportSize({width:1100,height:900});
  await button("Program").click();
  await go(6);await rgb(1,3);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.setViewportSize({width:1540,height:1040});
  await button("Projects").click();
  await page.getByRole("button",{name:/^CP1-A verification/}).click();
  await waitStatus(new RegExp("Saved · r"+persisted.revision+"$"));
  assert.deepEqual(await read(),persisted);
  const ruler = await page.locator(".ruler").boundingBox();
  assert.ok(ruler);
  const cursorX = frame => ruler.x + frame*8 + 2;
  const cursorY = ruler.y + ruler.height/2;
  await page.mouse.move(cursorX(0),cursorY);
  await page.mouse.down();
  for(let index=0;index<20;index++)await page.mouse.move(cursorX(index%2===0?1:16),cursorY);
  await page.mouse.move(cursorX(7),cursorY);
  await page.mouse.up();
  await rgb(1,4);
  await page.keyboard.press("ArrowLeft");
  await rgb(1,3);
  console.log("Caption, audio, playback transition, refresh and process restart passed");

  // One real save is held after server commit. Another edit occurs through the UI while it is in flight.
  const intercepted = deferred(), deliver = deferred(), requests = [];
  const holdFirst = async route => {
    if(route.request().method()!=="PUT")return route.continue();
    requests.push(route.request());
    const result = await route.fetch();
    assert.equal(result.status(),200,await result.text());
    if(requests.length===1){intercepted.release();await deliver.promise}
    await route.fulfill({response:result});
  };
  await page.route(origin+timeline,holdFirst);
  await clip(0).click();
  await field("Clip gain (0–1000)").fill("600");
  await button("Save now").click();
  await intercepted.promise;
  await button("Music").click();
  await field("Music gain (0–1000)").fill("400");
  deliver.release();
  await page.waitForFunction(()=>document.querySelector(".save-state").textContent.startsWith("Saved"));
  doc = await read();
  assert.equal(doc.sequence[0].audio.gain_milli,600);
  assert.ok(doc.sequence[0].provenance.modified_fields.includes("audio"));
  assert.equal(doc.music.gain_milli,400);
  assert.equal(requests.length,2);
  assert.notEqual(requests[0].headers()["idempotency-key"],requests[1].headers()["idempotency-key"]);
  assert.equal(requests[1].headers()["if-match"],'"rev-'+(doc.revision-1)+'"');
  await page.unroute(origin+timeline,holdFirst);
  console.log("Edits during a held save passed");

  // Simulate an ambiguous loss after actual server commit. Only transport is intercepted.
  const replays=[];
  const lose = async route=>{
    const req=route.request();
    if(req.method()!=="PUT")return route.continue();
    replays.push({body:req.postData(),key:req.headers()["idempotency-key"],tag:req.headers()["if-match"]});
    const response=await route.fetch();
    assert.equal(response.status(),200,await response.text());
    if(replays.length===1)await route.abort("connectionreset");else await route.fulfill({response});
  };
  await page.route(origin+timeline,lose);
  await button("Music").click();
  await field("Music gain (0–1000)").fill("420");
  await button("Save now").click();
  await waitStatus(/^Save error/);
  const committed = await read();
  await button("Save now").click();
  await waitStatus(/^Saved/);
  assert.equal(replays.length,2);
  assert.deepEqual(replays[0],replays[1]);
  assert.deepEqual(await read(),committed);
  await page.unroute(origin+timeline,lose);
  console.log("Lost response replayed with identical body, key and ETag");

  // A separate client advances the head, forcing a stale save through the UI.
  const remote = await remoteGain(committed,550);
  await field("Music gain (0–1000)").fill("480");
  await button("Save now").click();
  await waitStatus(/^Conflict/);
  assert.equal(await field("Music gain (0–1000)").inputValue(),"480");
  assert.deepEqual(await read(),remote);
  await screenshot("11-conflict","Conflict retains local gain 480 while the persisted head has gain 550");
  await button("Use server revision").click();
  assert.equal(await field("Music gain (0–1000)").inputValue(),"550");

  replays.length=0;
  await page.route(origin+timeline,lose);
  await field("Music gain (0–1000)").fill("560");
  await button("Save now").click();
  await waitStatus(/^Save error/);
  const newer = await remoteGain(await read(),575);
  await button("Save now").click();
  await waitStatus(/^Conflict/);
  assert.deepEqual(replays[0],replays[1]);
  assert.equal(await field("Music gain (0–1000)").inputValue(),"560");
  assert.deepEqual(await read(),newer);
  await button("Use server revision").click();
  assert.equal(await field("Music gain (0–1000)").inputValue(),"575");
  await page.unroute(origin+timeline,lose);
  console.log("Stale PUT and superseded replay both required explicit conflict resolution");

  await clip(0).click();
  await choose(b);
  await button("Replace with selected source").click();
  doc = await saved();
  assert.equal(doc.sequence[0].asset_id,b.id);
  assert.equal(doc.sequence[0].id,persisted.sequence[0].id);
  await button("Delete clip").click();
  await waitClips(2);await saved();
  await button("History").click();
  await page.getByRole("button",{name:new RegExp("^Inspect r"+persisted.revision+" ·")}).click();
  await button("Restore r"+persisted.revision+" as new revision").click();
  doc = await saved();
  assert.deepEqual(doc.sequence,persisted.sequence);
  assert.deepEqual(await read(root+"/versions/"+persisted.revision),persisted);
  assert.ok(doc.revision>persisted.revision);
  const restored = doc.revision;

  await clip(0).click();
  const handle = await page.locator('[data-trim-edge="out"]').boundingBox();
  assert.ok(handle);
  const x = handle.x + handle.width/2, y = handle.y + handle.height/2;
  await page.mouse.move(x,y);
  await page.mouse.down();
  await page.mouse.move(x-8,y,{steps:4});
  await page.mouse.up();
  assert.equal((await saved()).sequence[0].src_out,persisted.sequence[0].src_out-1);
  await button("Undo").click();
  await saved();
  await clip(2).dragTo(clip(0));
  assert.equal((await saved()).sequence[0].id,persisted.sequence[2].id);
  await button("Undo").click();
  assert.deepEqual((await saved()).sequence,persisted.sequence);
  console.log("Pointer trim and drag reorder used the same validated commands");

  py("from cutback.v2 import store; from cutback.v2.api import database_path\nwith store.transaction(database_path(),write=True) as db: db.execute('UPDATE sessions SET expires=0')");
  await button("Music").click();
  await field("Music gain (0–1000)").fill("300");
  await button("Save now").click();
  await waitStatus(/^Save error/);
  await button("Pair again").click();
  await field("Pairing code").fill(pairingCode());
  await button("Pair browser").click();
  await waitStatus(/^Saved/);
  assert.equal((await read()).music.gain_milli,300);
  console.log("Session expiry preserved a pending edit through re-pairing");

  py("from pathlib import Path; from cutback.v2 import store; from cutback.v2.api import database_path; p=database_path(); db=store.connect(p); key=db.execute('SELECT storage_key FROM assets WHERE id=?', ('"+a.id+"',)).fetchone()[0]; (p.with_name(p.name+'.media')/key/'preview.mp4').unlink()");
  await page.reload();
  await page.getByText("Program media unavailable.",{exact:false}).waitFor();
  await button("Sign out").click();
  await field("Pairing code").waitFor();
  assert.equal((await page.request.get(origin+root+"/assets/"+b.id+"/content?variant=proxy")).status(),401);
  if(evidence)writeFileSync(join(evidence,"manifest.json"),JSON.stringify(artifacts,null,2)+"\n");
  console.log("Project",project,"persisted r"+persisted.revision,"restored as r"+restored,"and browser verified 11 evidence states");
}

(async()=>{
  let backend, vite, browser;
  try {
    if(evidence)mkdirSync(evidence,{recursive:true});
    await free(8000); await free(5173);
    py("from cp1b_fixtures import generate; from pathlib import Path; import sys; generate(Path(sys.argv[1])/'inputs')");
    async function restart() {
      await stop(backend);
      backend=api();
      await ready(backend,"http://127.0.0.1:8000/api/v2/session",401);
    }
    await restart();
    vite=spawn(resolve("frontend/node_modules/.bin/vite"),["preview","--mode","v2"],{cwd:"frontend",env,stdio:"ignore"});
    await ready(vite,origin+"/editor.html",200);
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || (process.platform === "linux" ? "/usr/bin/chromium" : undefined),chromiumSandbox:true,headless:true,env});
    const page=await browser.newPage({viewport:{width:1540,height:1040}});
    page.setDefaultTimeout(12000);
    try {
      await qualify(page,restart);
    } catch (error) {
      const alerts = await page.getByRole("alert").allTextContents();
      if (alerts.length) console.error("Editor alerts:", alerts.join(" | "));
      console.error("Editor headings:", await page.getByRole("heading").allTextContents());
      throw error;
    }
    console.log("PASS Chromium",browser.version(),"production editor, real API, native preview and revision recovery");
  } finally {
    await browser?.close();
    await stop(vite);
    await stop(backend);
    rmSync(dir,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e.stack);process.exitCode=1});
