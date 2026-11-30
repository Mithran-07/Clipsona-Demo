/* Probe/decode the downloaded files independently of the job's metadata. */
const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");

const sampleRate = 48000;
const samplesPerFrame = 1600;
const width = 720;
const height = 1280;
const count = 22;
function decode(file, options) {
  return execFileSync("ffmpeg", ["-nostdin","-v","error","-i",file,...options,"-"], {maxBuffer:12*1024*1024});
}

function verifyExport(file, index) {
  const info = JSON.parse(execFileSync("ffprobe", ["-v","error","-count_frames","-show_streams","-of","json",file]));
  const [video,audio] = info.streams;
  assert.deepEqual(
    [video.codec_name, video.width, video.height, video.pix_fmt, video.sample_aspect_ratio,
      video.avg_frame_rate, Number(video.nb_read_frames), audio.codec_name, Number(audio.sample_rate), audio.channels],
    ["h264", width, height, "yuv420p", "1:1", "30/1", count, "aac", sampleRate, 2],
  );
  assert.ok(Math.abs(Number(audio.duration)-count/30)<0.002, audio.duration);
  const colors = decode(file, ["-an","-vf","crop=2:2:360:640","-threads","1","-pix_fmt","rgb24","-f","rawvideo"]);
  const markers = [];
  const expected = [...Array(4).fill(0), ...Array(12).fill(1), ...Array(6).fill(2)];
  assert.equal(colors.length,count*12);
  for (let f=0; f<count; f++) {
    const pixel = Array.from(colors.subarray(f*12,f*12+3));
    assert.ok(pixel[expected[f]]>225 && pixel.every((v,i)=>i===expected[f] || v<24), String(pixel));
    markers.push(pixel);
  }
  const cropWidth=488, cropHeight=160;
  const cat = decode(file, ["-an","-vf","crop=488:160:116:880","-threads","1","-pix_fmt","rgb24","-f","rawvideo"]);
  assert.equal(cat.length,count*cropWidth*cropHeight*3);
  const captionBounds=[];
  for (let f=0; f<count; f++) {
    let minX=cropWidth, maxX=-1, minY=cropHeight, maxY=-1;
    for (let row=0; row<cropHeight; row++) {
      for (let col=0; col<cropWidth; col++) {
        const i=((f*cropHeight+row)*cropWidth+col)*3;
        if (cat[i]>=195 && cat[i+1]>=195 && cat[i+2]>=195) {
          minX=Math.min(minX,col); maxX=Math.max(maxX,col);
          minY=Math.min(minY,row); maxY=Math.max(maxY,row);
        }
      }
    }
    assert.equal(maxX>=0, f>=2 && f<10, "Caption visibility at frame "+f);
    if (maxX>=0) {
      assert.ok(Math.abs((minX+maxX)/2+116-360)<12, String({minX,maxX}));
      assert.ok(Math.abs((minY+maxY)/2+880-960)<12, String({minY,maxY}));
      captionBounds.push({frame:f,width:maxX-minX+1,height:maxY-minY+1,center:[116+(minX+maxX)/2,880+(minY+maxY)/2]});
    }
  }

  const pcm=decode(file, ["-vn","-af","pan=mono|c0=c0","-f","f32le"]);
  assert.ok(pcm.length/4 >= count*samplesPerFrame && pcm.length/4 <= count*samplesPerFrame+1024);
  function signal(first,last) {
    let energy=0, re440=0, im440=0, re880=0, im880=0, weightSum=0;
    const size=(last-first)*samplesPerFrame;
    for (let k=0; k<size; k++) {
      const v=pcm.readFloatLE((first*samplesPerFrame+k)*4);
      energy+=v*v;
      const w=0.5-0.5*Math.cos(2*Math.PI*k/(size-1));
      const phase=2*Math.PI*440*k/sampleRate;
      re440+=v*w*Math.cos(phase); im440+=v*w*Math.sin(phase);
      re880+=v*w*Math.cos(phase*2); im880+=v*w*Math.sin(phase*2);
      weightSum+=w;
    }
    return {rms:Math.sqrt(energy/size), hz440:2*Math.hypot(re440,im440)/weightSum,
      hz880:2*Math.hypot(re880,im880)/weightSum};
  }
  const red=signal(1,3), green=signal(6,11), exhaustion=signal(14,15), blue=signal(17,21);
  assert.ok(red.hz880>0.015 && Math.abs(red.hz880-green.hz880)<0.015, JSON.stringify({red,green}));
  assert.ok(green.hz440<0.002, JSON.stringify(green));
  assert.ok(exhaustion.rms<0.001, JSON.stringify(exhaustion));
  assert.ok(blue.hz440>0.05 && blue.hz880<0.002, JSON.stringify(blue));
  assert.ok(index===1 ? red.hz440/blue.hz440>0.42 && red.hz440/blue.hz440<0.58 : red.hz440<0.002,
    JSON.stringify({red,blue}));
  return {
    width,height,fps:30,frames:count,videoCodec:video.codec_name,pixelFormat:video.pix_fmt,
    audioCodec:audio.codec_name,sampleRate,audioDuration:Number(audio.duration),decodedSamples:pcm.length/4,
    markers,captionWidth:captionBounds[0].width,captionBounds,audio:{red,green,exhaustion,blue},
  };
}

module.exports = {verifyExport};
