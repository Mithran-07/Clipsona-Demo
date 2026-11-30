// Run from the checkout root. Requires Node 24, Playwright, sandboxed Chromium and free loopback ports 5173/8000.
const {chromium}=require("playwright");
const {spawn,execFileSync}=require("node:child_process");
const {mkdtempSync,readFileSync,rmSync}=require("node:fs");
const {tmpdir}=require("node:os");
const {join,resolve}=require("node:path");
const assert=require("node:assert/strict");
const {once}=require("node:events");
const net=require("node:net");
const dir=mkdtempSync(join(tmpdir(),"cutback-browser-"));
const env={...process.env,PYTHONPATH:resolve("backend")+":"+resolve("scripts"),CUTBACK_V2_DB:join(dir,"state.sqlite"),
  XDG_CONFIG_HOME:join(dir,"config"),XDG_CACHE_HOME:join(dir,"cache")};
const python=resolve(".venv/bin/python"), origin="http://127.0.0.1:5173";
const py=code=>execFileSync(python,["-c",code,dir],{env,encoding:"utf8"}).trim();
const api=()=>spawn(python,["-m","uvicorn","cutback.v2.api:create_app","--factory","--host","127.0.0.1","--port","8000","--no-proxy-headers"],{env,stdio:"ignore"});
async function stop(p){if(p && p.exitCode===null && !p.signalCode){const done=once(p,"exit");p.kill("SIGTERM");await done;}}
async function free(port){const s=net.createServer();await new Promise((ok,fail)=>s.once("error",fail).listen(port,"127.0.0.1",ok));await new Promise(ok=>s.close(ok));}
async function ready(p,url,status){
  for(let i=0;i<120;i++){
    if(p.exitCode!==null)throw Error("local service exited");
    try{if((await fetch(url)).status===status)return;}catch{}
    await new Promise(ok=>setTimeout(ok,100));
  }throw Error("local service readiness timeout");
}
(async()=>{
  let backend,vite,browser;
  try {
    await free(8000);await free(5173);
    py("from cp1b_fixtures import generate;from pathlib import Path;import sys;generate(Path(sys.argv[1])/'inputs')");
    backend=api();await ready(backend,"http://127.0.0.1:8000/api/v2/session",401);
    vite=spawn(resolve("frontend/node_modules/.bin/vite"),["--host","127.0.0.1","--port","5173","--strictPort","--mode","v2"],{cwd:"frontend",env,stdio:"ignore"});
    await ready(vite,origin+"/media.html",200);
    const bootstrap=py(`from cutback.v2 import store, projects
from cutback.v2.api import database_path
import json
path=database_path()
with store.transaction(path,write=True) as db:
 db.execute("INSERT INTO workspaces VALUES('other','Other')")
 other=projects.create(db,'other','Other project','local')['id']
print(json.dumps([store.pairing_code(path),other]))`);
    const [code,other]=JSON.parse(bootstrap);
    browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH || (process.platform === "linux" ? "/usr/bin/chromium" : undefined),chromiumSandbox:true,headless:true,env});
    const page=await browser.newPage();
    page.setDefaultTimeout(20000);
    await page.goto(origin+"/media.html");
    await page.getByLabel("Pairing code").fill(code);await page.getByRole("button",{name:"Pair",exact:true}).click();
    await page.getByLabel("Project name").fill("Browser media");await page.getByRole("button",{name:"Create project"}).click();
    await page.waitForURL(/project=/);
    const project=new URLSearchParams(new URL(page.url()).hash.slice(1)).get("project");
    const route="/api/v2/workspaces/w_demo/projects/"+project+"/assets";
    const ids=[];
    for(const [source,label,kind,mime] of [["a.mp4","take.mp4","video","video/mp4"],["b.mp4","take.mp4","video","video/mp4"],["music.wav","tone.wav","music","audio/wav"]]){
      await page.getByLabel("Media file").setInputFiles({name:label,mimeType:mime,buffer:readFileSync(join(dir,"inputs",source))});
      await page.getByLabel("Kind").selectOption(kind);await page.getByRole("checkbox").check();
      const wait=page.waitForResponse(r=>r.url()===origin+route && r.request().method()==="POST");
      await page.getByRole("button",{name:"Upload",exact:true}).click();
      const response=await wait;
      assert.equal(response.status(),201,await response.text());
      const {asset}=await response.json();ids.push(asset.id);assert.equal(asset.label,label);
      assert.equal(asset.has_audio,source!=="b.mp4");
      await page.locator('[data-asset-id="'+asset.id+'"]').click();
      const media=page.locator("#monitor "+(kind==="video"?"video":"audio"));
      await media.evaluate(async player=>{
        player.muted=true;
        await player.play();
        if(player.currentTime<0.035) await new Promise(ok=>player.addEventListener("timeupdate",ok,{once:true}));
        if(!(player.currentTime>0))throw Error("media clock did not advance");
        player.pause();
      });
      if(kind==="music")continue;
      const frames=source==="a.mp4"?[3,8]:[6];
      for(const f of frames){
        const rgb=await media.evaluate(async (video,frame)=>{
          const target=frame/30;
          const seek=new Promise(ok=>video.addEventListener("seeked",ok,{once:true}));
          video.currentTime=target;
          await seek;
          const canvas=document.createElement("canvas");
          canvas.width=video.videoWidth;canvas.height=video.videoHeight;
          const ctx=canvas.getContext("2d");ctx.drawImage(video,0,0);
          return Array.from(ctx.getImageData(canvas.width>>1,canvas.height>>1,1,1).data).slice(0,3);
        },f);
        const primary=source==="b.mp4"?1:f<6?0:2;
        assert(rgb[primary]>210 && rgb.every((v,i)=>i===primary||v<60));
        console.log(source,"frame",f,"RGB",rgb.join(","));
      }
    }
    assert.equal(new Set(ids).size,3);
    async function reopenLibrary() {
      await page.reload();
      const buttons = page.locator("[data-asset-id]");
      await buttons.nth(2).waitFor();
      const listed = await buttons.evaluateAll(nodes => nodes.map(node => node.dataset.assetId));
      assert.deepEqual(listed.sort(), [...ids].sort());
    }
    await reopenLibrary();
    await stop(backend);backend=api();await ready(backend,"http://127.0.0.1:8000/api/v2/session",401);
    await reopenLibrary();
    const url=route+"/"+ids[0]+"/content?variant=proxy";
    const status=path=>page.evaluate(async path=>(await fetch(path,{headers:{Range:"bytes=0-15"}})).status,path);
    assert.equal(await status(url),206);
    const sibling=await page.evaluate(async()=>{const m=await import("/src/mediaApi.ts");return (await m.createProject("w_demo","Sibling",(await m.recoverSession()).csrf_token,crypto.randomUUID())).id});
    assert.equal(await status(url.replace(project,sibling)),404);
    assert.equal(await status(url.replace("w_demo","other").replace(project,other)),404);
    const anonymous=await browser.newContext();assert.equal((await anonymous.request.get(origin+url)).status(),401);await anonymous.close();
    await page.getByRole("button",{name:"Sign out"}).click();await page.getByRole("status").filter({hasText:"Signed out"}).waitFor();
    assert.equal(await status(url),401);
    console.log("PASS",browser.version(),"paired, 3 uploads, native playback, seek, refresh, process restart, isolation and logout");
  } finally {
    await browser?.close();
    await stop(vite);
    await stop(backend);
    rmSync(dir, { recursive: true, force: true });
  }
})().catch(e=>{console.error(e.message);process.exitCode=1});
