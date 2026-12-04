/* Measure the actual HTMLMediaElement audio routed by Studio through Web Audio. */
const assert = require("node:assert/strict");

async function measurePreview(page, button, field, segments) {
  await page.evaluate(() => {
    window.previewProbe = {sources: new WeakMap()};
  });
  async function measure(frame, channel) {
    await field("Playhead frame").fill(String(frame));
    const play = button("Play program");
    await play.evaluate((control, channel) => {
      const probe = window.previewProbe;
      probe.result = null;
      control.addEventListener("click", async () => {
        try {
          probe.context ??= new AudioContext();
          const context = probe.context;
          await context.resume();
          const video = document.querySelector(".program video");
          const media = channel === "clip" ? video : document.querySelector(".monitor audio:not([controls])");
          if (!media) throw Error("Missing program media element");
          let entry = probe.sources.get(media);
          if (!entry) {
            const source = context.createMediaElementSource(media);
            const analyser = context.createAnalyser();
            analyser.fftSize = 2048;
            analyser.smoothingTimeConstant = 0;
            source.connect(analyser);
            analyser.connect(context.destination);
            entry = {source, analyser};
            probe.sources.set(media, entry);
          }
          const {analyser} = entry;
          const waveform = new Float32Array(analyser.fftSize);
          const spectrum = new Float32Array(analyser.frequencyBinCount);
          const start = performance.now();
          let firstTime = null, lastTime = null, rms = 0, dominantHz = 0, sampleWindows = 0;
          function collect() {
            if (!video.paused && media.currentTime >= 0.10 && !media.paused) {
              firstTime ??= media.currentTime;
              lastTime = media.currentTime;
              analyser.getFloatTimeDomainData(waveform);
              const value = Math.sqrt(waveform.reduce((sum,n)=>sum + n*n, 0) / waveform.length);
              sampleWindows++;
              if (value > rms) {
                rms = value;
                analyser.getFloatFrequencyData(spectrum);
                const bin = spectrum.findIndex(n => n === Math.max(...spectrum));
                dominantHz = bin * context.sampleRate / analyser.fftSize;
              }
            }
            if (performance.now() - start < 520 && video.isConnected && !video.ended) {
              requestAnimationFrame(collect);
            } else {
              probe.result = {rms, dominantHz, firstTime, lastTime, sampleWindows, sampleRate:context.sampleRate};
            }
          }
          requestAnimationFrame(collect);
        } catch (error) {
          probe.result = {error: String(error)};
        }
      }, {once:true});
    }, channel);
    await play.click();
    await page.waitForFunction(() => window.previewProbe.result !== null);
    const result = await page.evaluate(() => window.previewProbe.result);
    assert.ok(!result.error, result.error);
    assert.ok(result.sampleWindows >= 2, JSON.stringify(result));
    const pause = button("Pause program");
    if (await pause.isVisible()) await pause.click();
    return result;
  }
  const evidence = {};
  await field("Mute music").check();
  await segments.nth(0).click();
  evidence.sourceUnity = await measure(0, "clip");
  await field("Clip gain (0–1000)").fill("500");
  evidence.sourceHalf = await measure(0, "clip");
  await field("Mute clip").check();
  evidence.sourceMuted = await measure(0, "clip");
  await segments.nth(1).click();
  assert.equal(await field("Mute clip").isDisabled(), true);
  evidence.silentSource = await measure(12, "clip");
  await segments.nth(0).click();
  await button("Music").click();
  await field("Mute music").uncheck();
  evidence.musicUnity = await measure(0, "music");
  await field("Music gain (0–1000)").fill("500");
  evidence.musicHalf = await measure(0, "music");
  await field("Mute music").check();
  evidence.musicMuted = await measure(0, "music");
  await page.evaluate(async () => {
    await window.previewProbe.context.close();
    delete window.previewProbe;
  });
  // Audio graph instrumentation remains attached to those DOM nodes. Reloading
  // in the caller before built-output playback guarantees fresh native elements.
  function check(prefix, target) {
    const unity = evidence[prefix+"Unity"], half = evidence[prefix+"Half"], muted = evidence[prefix+"Muted"];
    assert.ok(unity.rms > 0.03 && Math.abs(unity.dominantHz-target) < 25, JSON.stringify(unity));
    assert.ok(Math.abs(half.dominantHz-target) < 25, JSON.stringify(half));
    const ratio = half.rms / unity.rms;
    assert.ok(ratio > 0.45 && ratio < 0.55, JSON.stringify({ratio,unity,half}));
    assert.ok(muted.rms < unity.rms / 1000, JSON.stringify(muted));
    evidence[prefix+"HalfRatio"] = ratio;
    evidence[prefix+"MuteRatio"] = muted.rms / unity.rms;
  }
  check("source", 440);
  check("music", 880);
  assert.ok(evidence.silentSource.rms < 0.00005, JSON.stringify(evidence.silentSource));
  return evidence;
}

module.exports = {measurePreview};
