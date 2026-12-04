/* Run from the checkout root after make build-v2. Only generated synthetic media is used. */
const assert = require("node:assert/strict");
const {spawn, execFileSync} = require("node:child_process");
const {once} = require("node:events");
const {createHash} = require("node:crypto");
const fs = require("node:fs");
const {createServer} = require("node:net");
const {tmpdir} = require("node:os");
const {join, resolve} = require("node:path");
const {chromium} = require("playwright");
const {measurePreview} = require("./render-preview-audio.cjs");
const {verifyExport} = require("./render-download-oracle.cjs");

const assistantMode = process.argv.includes("--assistant");
const firstCutMode = process.argv.includes("--first-cut");
const analysisMode = process.argv.includes("--analysis");
const commandMode = process.argv.includes("--commands");
const origin = "http://127.0.0.1:5173";
const privateDir = fs.mkdtempSync(join(tmpdir(),"clipsona-export-"));
const evidence = fs.mkdtempSync(join(process.env.CP2B_EVIDENCE || tmpdir(),assistantMode ? "cp3c-browser-" : firstCutMode ? "cp3b-browser-" : analysisMode ? "cp3a-browser-" : commandMode ? "cp2a-browser-" : "cp2b-browser-"));
const env = {...process.env, PYTHONPATH:[resolve("backend"),resolve("scripts")].join(":"),
  CUTBACK_V2_DB:join(privateDir,"registry.sqlite"), XDG_CONFIG_HOME:join(privateDir,"config"),
  XDG_CACHE_HOME:join(privateDir,"cache")};
const python = resolve(".venv/bin/python");
const py = code => execFileSync(python,["-c",code,privateDir],{env,encoding:"utf8"}).trim();
const result = {screenshots:[],renders:[]};

async function free(port) {
  const s = createServer();
  await new Promise((ok,fail)=>s.once("error",fail).listen(port,"127.0.0.1",ok));
  await new Promise(ok=>s.close(ok));
}
async function waitServer(proc,url,status) {
  for(let i=0;i<150;i++){
    if(proc.exitCode!==null)throw Error("Server failed to start: "+url);
    try {if((await fetch(url)).status===status)return} catch{}
    await new Promise(ok=>setTimeout(ok,100));
  }
  throw Error("Timed out starting "+url);
}
async function stop(proc) {
  if(!proc || proc.exitCode!==null || proc.signalCode)return;
  const ended=once(proc,"exit"); proc.kill("SIGTERM"); await ended;
}

async function verifyProxy(page, root, name, asset, expectedFrames, audioExpected) {
  const path = join(privateDir, "proxy-" + name + ".mp4");
  const response = await page.request.get(root + "/assets/" + asset.id + "/content?variant=proxy");
  assert.equal(response.status(), 200);
  fs.writeFileSync(path, await response.body());
  const {streams, frames} = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-show_streams", "-show_frames", "-show_entries",
    "stream=codec_type,codec_name,has_b_frames,time_base,sample_rate,channels:frame=media_type,pts,key_frame,pict_type,nb_samples",
    "-of", "json", path,
  ]));
  const audio = streams.find(s => s.codec_type === "audio");
  assert.equal(Boolean(audio), audioExpected);
  if (audio) assert.deepEqual([audio.codec_name, audio.sample_rate, audio.channels], ["aac", "48000", 2]);
  const video = streams.find(s => s.codec_type === "video");
  const picture = frames.filter(f => f.media_type === "video");
  const sound = frames.filter(f => f.media_type === "audio");
  if (audio) {
    assert.equal(sound[0].pts, 0);
    const samples = sound.reduce((n, block) => n + block.nb_samples, 0);
    assert.ok(Math.abs(samples - asset.frame_count * 1600) <= 1024, String(samples));
  }
  assert.equal(picture.length, expectedFrames);
  if (video) {
    const [num, den] = video.time_base.split("/").map(Number);
    for (const [index, f] of picture.entries()) assert.equal(f.pts * num * 30, index * den);
  }
  return {
    frames: picture.length,
    pts: picture.map(f => f.pts),
    timeBase: video?.time_base ?? null,
    bFrames: video?.has_b_frames ?? null,
    keyframeIndices: picture.flatMap((f, i) => f.key_frame ? [i] : []),
    pictureTypes: picture.map(f => f.pict_type).join(""),
    audioHz: audio ? Number(audio.sample_rate) : null,
    audioSamples: audio ? sound.reduce((n, block) => n + block.nb_samples, 0) : null,
  };
}
async function qualify(page) {
  const button = name => page.getByRole("button",{name,exact:true});
  const field = name => page.getByLabel(name,{exact:!["Music asset","Media kind","Caption cue"].includes(name)});
  const segments = page.locator(".video-lane [data-segment]");
  const code = py("from cutback.v2 import store; from cutback.v2.api import database_path; print(store.pairing_code(database_path()))");
  await page.goto(origin+"/editor.html");
  await field("Pairing code").fill(code); await button("Pair browser").click();
  await field("Project name").fill("CP2 export qualification");
  await button("Create manual project").click();
  const saveState=page.locator(".save-state");
  await saveState.filter({hasText:"Saved · r1"}).waitFor();
  const project=new URLSearchParams(new URL(page.url()).hash.slice(1)).get("project");
  result.project=project;
  const root=origin+"/api/v2/workspaces/w_demo/projects/"+project;
  async function read(url){
    const r=await page.request.get(url); assert.equal(r.status(),200);return r.json();
  }
  async function save(){
    if(await button("Save now").isEnabled())await button("Save now").click();
    await saveState.filter({hasText:/^Saved · r\d+$/}).waitFor();
    const doc=await read(root+"/timeline");
    assert.equal(await saveState.textContent(),"Saved · r"+doc.revision);
    return doc;
  }
  async function snap(name,revision){
    const file=name+".png";await page.screenshot({path:join(evidence,file),fullPage:true});
    result.screenshots.push({file,revision});
  }
  async function upload(name,kind){
    await field("Media file").setInputFiles(join(privateDir,"inputs",name));
    await field("Media kind").selectOption(kind);
    await field("I have rights to use this file").check();
    const posted=page.waitForResponse(r=>r.url()===root+"/assets"&&r.request().method()==="POST");
    await button("Upload asset").click();
    const r=await posted;assert.equal(r.status(),201,await r.text());
    return (await r.json()).asset;
  }
  if(firstCutMode || assistantMode) {
    result[assistantMode?"assistant":"firstCut"]=await require("./first-cut-browser.cjs").qualify({page,button,field,upload,read,save,snap,evidence,py,python,root,assistant:assistantMode});
    return;
  }
  const a=await upload("a.mp4","video"), b=await upload("b.mp4","video"), music=await upload("music.wav","music");
  assert.ok(a.has_audio);assert.equal(b.has_audio,false);
  if (analysisMode) {
    result.analysis=await require("./analysis-browser.cjs").qualify({page,button,field,upload,read,root,snap,evidence,py,a});
    await button("Clip").click();
  }
  if (commandMode) {
    const {commandRevision} = require("./command-browser.cjs");
    result.commands = await commandRevision({page,root,read,saveState,segments,a,b,music,python,env});
  } else {
    for(const asset of [a,b]){
      await page.locator('[data-asset="'+asset.id+'"]').click();
      await button("Add to sequence").click();
    }
    await button("Music").click();await field("Music asset").selectOption(music.id);
    result.preview=await measurePreview(page,button,field,segments);
    console.log("Measured program element audio:",JSON.stringify(result.preview));
    const short=await upload("short.mp4","video"), vfr=await upload("vfr.mp4","video");
    result.proxies={};
    for (const [name,asset,frames,hasAudio] of [
      ["sourceA",a,12,true], ["sourceB",b,12,false], ["short",short,6,false], ["vfrConform",vfr,12,false], ["music",music,0,true],
    ]) {
      result.proxies[name]=await verifyProxy(page,root,name,asset,frames,hasAudio);
    }
    console.log("Proxy PTS and stream qualification:",JSON.stringify(result.proxies));
    if(process.argv.includes("--audio-only"))return;

    await segments.nth(0).click();
    await field("Clip in").fill("2");await button("Apply trim").click();
    await field("Playhead frame").fill("4");await button("Split at playhead").click();
    await segments.nth(2).click();await button("Move earlier").click();
    await segments.nth(0).click();await field("Mute clip").uncheck();
    await field("Clip gain (0–1000)").fill("500");
    await segments.nth(2).click();await field("Mute clip").uncheck();
    await field("Clip gain (0–1000)").fill("1000");
    await button("Music").click();
    await field("Music offset (frames)").fill("2");await field("Music gain (0–1000)").fill("350");
    await field("Mute music").uncheck();
    await field("Playhead frame").fill("2");await button("Caption").click();
    await field("Caption text").fill("draft");await field("End frame").fill("10");
    await button("Add caption").click();await field("Caption text").fill("I");await button("Update caption").click();
  }
  const first=await save();
  assert.deepEqual(first.sequence.map(s=>[s.asset_id,s.src_in,s.src_out]),[[a.id,2,6],[b.id,0,12],[a.id,6,12]]);
  assert.equal(first.captions[0].start,2);assert.equal(first.captions[0].end,10);
  await page.reload();
  await saveState.filter({hasText:"Saved · r"+first.revision}).waitFor();
  assert.deepEqual(await read(root+"/timeline"),first);
  await snap("01-reopened",first.revision);

  async function exportOne(index){
    const route=root+"/renders";
    const isCreation=response=>response.url()===route && response.request().method()==="POST";
    let creating;
    let lost;
    if (index===1) {
      await page.route(route, async intercepted => {
        if(intercepted.request().method()!=="POST"){await intercepted.continue();return}
        try {
          const response=await intercepted.fetch();
          lost={status:response.status(),job:await response.json().catch(()=>null),
            key:intercepted.request().headers()["idempotency-key"],body:intercepted.request().postData()};
          await intercepted.abort("connectionreset");
        } catch {
          await intercepted.abort().catch(()=>{});
        }
      });
      await button("Export MP4").click();
      await button("Retry same request").waitFor();
      assert.ok(lost?.job?.id, "Expected successful render creation before losing the response, got HTTP " + lost?.status);
      await page.unroute(route);
      creating=page.waitForResponse(isCreation);
      await button("Retry same request").click();
    } else {
      creating=page.waitForResponse(isCreation);
      await button("Export MP4").click();
    }
    const creation=await creating;assert.ok(creation.ok(),await creation.text());
    const job=await creation.json();
    if (lost) {
      assert.equal(job.id,lost.job.id);
      assert.equal(creation.request().headers()["idempotency-key"],lost.key);
      assert.equal(creation.request().postData(),lost.body);
      result.replayedCreation={job:job.id,revision:job.revision};
    }
    const doc=await read(root+"/versions/"+job.revision);
    assert.equal(doc.captions[0].text,index===1?"I":"WIDE TEXT");
    assert.equal(doc.sequence[0].audio.mute,index===2);
    const link=page.getByRole("link",{name:"Download MP4"}).and(page.locator('a[href*="/'+job.id+'/content"]'));
    await link.waitFor({timeout:60000});
    const content=new URL(await link.getAttribute("href"),origin);
    assert.ok(content.pathname.endsWith("/"+job.id+"/content"),content.pathname);
    await page.waitForFunction(id=>{
      const v=document.querySelector('video[aria-label="Export preview"]');
      return v?.src.includes("/"+id+"/content") && v.readyState>=2;
    },job.id,{timeout:60000});
    const video=page.getByLabel("Export preview",{exact:true});
    await video.evaluate(async v=>{
      v.currentTime=0;
      await v.play();
      if(v.currentTime===0)await new Promise(ok=>v.addEventListener("timeupdate",ok,{once:true}));
      if(!(v.currentTime>0 && v.videoWidth===720 && v.videoHeight===1280))throw Error("No decoded export playback");
      v.pause();
    });
    const complete=await read(root+"/renders/"+job.id);
    assert.equal(complete.state,"completed");assert.equal(complete.revision,doc.revision);
    const download=page.waitForEvent("download");await link.click();
    const item=await download;assert.equal(await item.failure(),null);
    const name="revision-"+doc.revision+"-"+job.id+".mp4";
    const file=join(evidence,name);await item.saveAs(file);
    const digest=createHash("sha256").update(fs.readFileSync(file)).digest("hex");
    assert.equal(digest,complete.output.sha256);
    const measured=verifyExport(file,index);
    await snap("0"+(index+1)+"-export-"+doc.revision,doc.revision);
    const seconds=(Date.parse(complete.finished_at)-Date.parse(complete.started_at))/1000;
    assert.ok(seconds>0 && seconds<180, String(seconds));
    result.renders.push({id:job.id,revision:doc.revision,timeline_digest:complete.timeline_digest,file:name,sha256:digest,seconds,
      server:complete.output,measured});
    return {doc,job,content:content.href,digest};
  }
  const one=await exportOne(1);assert.deepEqual(one.doc,first);
  await segments.nth(0).click();await field("Mute clip").check();
  await button("Caption").click();await field("Caption cue").selectOption(first.captions[0].id);
  await field("Caption text").fill("WIDE TEXT");await button("Update caption").click();
  // Export while the save coordinator may still be dirty. Only the acknowledged document is eligible.
  const two=await exportOne(2);
  assert.ok(two.doc.revision>one.doc.revision);
  assert.notEqual(two.job.id,one.job.id);
  assert.ok(result.renders[1].measured.captionWidth>result.renders[0].measured.captionWidth+80);
  for(const render of [one,two]){
    const current=await read(root+"/renders/"+render.job.id);
    assert.equal(current.revision,render.doc.revision);
    const response=await page.request.get(render.content);
    assert.equal(response.status(),200);
    assert.equal(createHash("sha256").update(await response.body()).digest("hex"),render.digest);
  }
  await button("Sign out").click();await field("Pairing code").waitFor();
  assert.equal((await page.request.get(one.content)).status(),401);
}
(async()=>{
  let api,vite,browser;
  let backendLog="";
  try{
    await free(8000);await free(5173);
    py("from cp1b_fixtures import generate; from pathlib import Path; import sys; generate(Path(sys.argv[1])/'inputs')");
    api=spawn(python,["-m","uvicorn","cutback.v2.api:create_app","--factory","--no-proxy-headers","--host","127.0.0.1","--port","8000"],{env,stdio:["ignore","ignore","pipe"]});
    api.stderr.on("data", chunk => {backendLog=(backendLog + chunk).slice(-16384)});
    await waitServer(api,"http://127.0.0.1:8000/api/v2/session",401);
    vite=spawn(resolve("frontend/node_modules/.bin/vite"),["preview","--mode","v2"],{cwd:"frontend",env,stdio:"ignore"});
    await waitServer(vite,origin+"/editor.html",200);
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || (process.platform === "linux" ? "/usr/bin/chromium" : undefined),chromiumSandbox:true,env});
    result.chromium=browser.version();
    const page=await browser.newPage({viewport:{width:1540,height:1040}});
    page.setDefaultTimeout(15000);
    try{await qualify(page)}catch(e){
      console.error("Studio alerts:",await page.getByRole("alert").allTextContents());throw e;
    }
    result.status="passed";console.log("PASS",process.argv.includes("--audio-only")?"preview audio":"browser edit, preview audio, two verified revision downloads");
  }catch(error){
    if(backendLog)console.error(backendLog);
    throw error;
  }finally{
    console.log("Evidence:",evidence);
    fs.writeFileSync(join(evidence,"manifest.json"),JSON.stringify(result,null,2)+"\n");
    await browser?.close();await stop(vite);await stop(api);fs.rmSync(privateDir,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e.stack);process.exitCode=1});
