"""Read decoded export frames/PCM independently of the renderer's own verification."""

import json
import subprocess
import time
import wave
from fractions import Fraction

import numpy as np
import pytest
from PIL import Image, ImageFont

from cp1b_fixtures import setup
from cutback.v2 import projects, rendering, store
from cutback.v2.assets.service import MediaService, Scope
from cutback.v2.timeline import TimelineV1, manual_provenance

RATE = 48_000
SPF = 1_600


@pytest.fixture(scope="module")
def fixture(tmp_path_factory):
    root = tmp_path_factory.mktemp("timeline-render") / "fixture"
    registered = setup(root)
    service = MediaService(root / "registry.sqlite")
    scope = Scope("local", "w_demo", registered["project_id"])
    refs = {name: entry["ref"] for name, entry in registered["assets"].items()}

    # A long, phase-stable changing-frequency track makes an incorrect *starting*
    # offset detectable independently of when the shorter bed runs out.
    samples = np.arange(RATE) / RATE
    track = np.where(samples < 0.5, np.sin(2 * np.pi * 880 * samples), np.sin(2 * np.pi * 1760 * samples))

    def register_music(name, signal):
        path = root / (name + ".wav")
        with wave.open(str(path), "wb") as out:
            out.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
            out.writeframes(np.repeat((signal * 32767).astype("<i2"), 2).tobytes())
        with path.open("rb") as f:
            refs[name] = service.ingest(scope, f, path.name, "music", rights_confirmed=True).model_dump()

    register_music("tones", track * 0.5)
    register_music("loud", 0.98 * np.sin(2 * np.pi * 440 * samples))
    source = root / "changing-linked-audio.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=red:s=96x64:r=30:d=1",
            "-f",
            "lavfi",
            "-i",
            r"aevalsrc=if(lt(t\,0.5)\,sin(2*PI*440*t)\,sin(2*PI*1320*t))/8:s=48000:d=1",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-c:a",
            "aac",
            str(source),
        ],
        check=True,
        timeout=20,
    )
    with source.open("rb") as f:
        refs["changing"] = service.ingest(scope, f, source.name, "video", rights_confirmed=True).model_dump()

    def export(segments, captions=(), music=None):
        with store.transaction(service.database, write=True) as db:
            head = projects.project_row(db, scope.workspace, scope.project)["head"]
            doc = projects.version(db, scope.workspace, scope.project, head).model_dump()
            doc.update(sequence=[], captions=list(captions), assets=[], music=None)
            used = set()
            cursor = 0
            for i, (name, first, end, gain, muted) in enumerate(segments):
                used.add(name)
                key = f"r{head}-s{i}"
                doc["sequence"].append(
                    dict(
                        id=key,
                        asset_id=refs[name]["id"],
                        src_in=first,
                        src_out=end,
                        start=cursor,
                        end=cursor + end - first,
                        audio=dict(mute=muted, gain_milli=gain),
                        provenance=manual_provenance(key).model_dump(),
                    )
                )
                cursor += end - first
            if music:
                name, first, gain, muted = music
                used.add(name)
                doc["music"] = dict(asset_id=refs[name]["id"], src_in=first, gain_milli=gain, mute=muted)
            doc["assets"] = [refs[name] for name in sorted(used)]
            rev = projects.save(db, scope.workspace, scope.project, scope.actor, head, TimelineV1.model_validate(doc))
        manifest = rendering.compile_manifest(service, scope, rev.revision, f"job-{rev.revision}")
        dest = root / f"r{rev.revision}"
        dest.mkdir(mode=0o700)
        before = time.monotonic()
        metadata = rendering.render(manifest, dest)
        print(f"r{rev.revision}: {cursor} frames, {time.monotonic() - before:.3f}s encode+verify; {metadata}")
        return dest / "output.mp4"

    return export, service, scope, refs


def probe(path):
    data = subprocess.check_output(
        ["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-of", "json", str(path)]
    )
    return json.loads(data)["streams"]


def decoded_rgb(path, vf, size):
    data = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-an",
            "-vf",
            vf,
            "-pix_fmt",
            "rgb24",
            "-threads",
            "1",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    w, h = size
    return np.frombuffer(data, dtype=np.uint8).reshape(-1, h, w, 3)


def pcm(path):
    # Preserve the first stereo channel rather than applying a downmix matrix.
    raw = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-af", "pan=mono|c0=c0", "-ar", str(RATE), "-f", "f32le", "-"]
    )
    return np.frombuffer(raw, dtype="<f4")


def rms(signal):
    return np.sqrt(np.mean(np.square(signal, dtype=np.float64)))


def peak(signal):
    return int(round(np.argmax(np.abs(np.fft.rfft(signal * np.hanning(len(signal))))) * RATE / len(signal)))


def tone_amplitude(signal, hz):
    w = np.hanning(len(signal))
    return 2 * abs(np.dot(signal * w, np.exp(-2j * np.pi * hz * np.arange(len(w)) / RATE))) / w.sum()


def vid(name, start, end, gain=1000, mute=False):
    return (name, start, end, gain, mute)


def check_colors(path, expected):
    frames = decoded_rgb(path, "scale=36:64:flags=area", (36, 64))
    assert len(frames) == len(expected)
    actual = frames[:, 32, 18].astype(int)
    colors = {"r": (255, 0, 0), "b": (0, 0, 255), "g": (0, 255, 0)}
    # +/-18 accommodates YUV420 and two H.264 generations.
    np.testing.assert_allclose(actual, [colors[c] for c in expected], rtol=0, atol=18)
    changes = [i for i, c in enumerate(expected) if i == 0 or c != expected[i - 1]]
    print("Decoded color runs at exact changes:", {i: actual[i].tolist() for i in changes})
    return frames


def check_presentation_clock(path, stream, frames):
    raw = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_frames",
            "-show_entries",
            "frame=best_effort_timestamp",
            "-of",
            "json",
            str(path),
        ]
    )
    actual = [
        Fraction(frame["best_effort_timestamp"]) * Fraction(stream["time_base"]) for frame in json.loads(raw)["frames"]
    ]
    assert actual == [Fraction(i, 30) for i in range(frames)]


def test_edit_sequence_boundaries_and_geometry(fixture):
    export, *_ = fixture
    original = export([vid("a", 0, 12), vid("b", 0, 12)])
    frames = check_colors(original, "r" * 6 + "b" * 6 + "g" * 12)
    # Cover must both fill the corners and remove A's white upper-left marker,
    # which lies entirely outside the centered portrait crop of the landscape.
    for y, x in [(2, 2), (2, 33), (61, 2), (61, 33)]:
        np.testing.assert_allclose(frames[0, y, x], [255, 0, 0], atol=18)
    # Save a different edit: reorder B, trim A into its blue region, reuse A.
    edited = export([vid("b", 1, 4), vid("a", 6, 7), vid("a", 2, 6), vid("a", 6, 9), vid("short", 0, 6)])
    check_colors(edited, "gggbrrrrbbb" + "g" * 6)
    streams = probe(edited)
    v, a = streams
    assert (v["codec_name"], v["pix_fmt"], v["width"], v["height"], v["sample_aspect_ratio"]) == (
        "h264",
        "yuv420p",
        720,
        1280,
        "1:1",
    )
    assert (v["avg_frame_rate"], int(v["nb_read_frames"]), a["codec_name"], int(a["sample_rate"]), a["channels"]) == (
        "30/1",
        17,
        "aac",
        RATE,
        2,
    )
    assert Fraction(a["duration_ts"]) * Fraction(a["time_base"]) == Fraction(17, 30)
    check_presentation_clock(edited, v, 17)
    encoded = edited.read_bytes()
    assert encoded.index(b"moov") < encoded.index(b"mdat")
    # Replace the first red frame by another source. Exactly one video frame.
    one = export([vid("b", 0, 1)])
    check_colors(one, "g")
    v, a = probe(one)
    check_presentation_clock(one, v, 1)
    assert Fraction(a["duration_ts"]) * Fraction(a["time_base"]) == Fraction(1, 30)
    sample = pcm(one)
    assert SPF <= len(sample) < SPF + 1024 and rms(sample) < 0.0003


def test_conformed_vfr_rotation_and_split(fixture):
    export, *_ = fixture
    # Cut A *at* the transition and again just after it. All 12 source frames
    # survive unchanged, even across adjacent segments from the same asset.
    path = export([vid("a", 0, 6), vid("a", 6, 7), vid("a", 7, 12), vid("rotate", 0, 6), vid("vfr", 1, 12)])
    frames = check_colors(path, "r" * 6 + "b" * 6 + "r" * 17)
    assert frames[12, 58, 3].min() > 225  # retained bottom-left rotated marker
    assert frames[12, 5, 3, 1] < 15
    print("Rotated lower-left/upper-left:", frames[12, 58, 3].tolist(), frames[12, 5, 3].tolist())


def glyph_signature(mask):
    ys, xs = np.where(mask)
    assert len(xs) > 50
    cropped = mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    norm = np.asarray(Image.fromarray(cropped).resize((96, 40), Image.Resampling.NEAREST))
    return norm, (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)


def test_caption_content_position_and_half_open_timing(fixture):
    export, *_ = fixture
    # Two adjacent caption intervals, and a revision that changes the first
    # caption. Compare the shape of the actual white ink against independent
    # font glyph masks; nonblank pixels or unequal file hashes cannot pass.
    words = ["IIII", "WWWW"]
    font = ImageFont.truetype("DejaVuSans-Bold.ttf", 64)
    templates = []
    for word in words:
        ink = font.getmask(word)
        templates.append(glyph_signature(np.asarray(ink).reshape(ink.size[::-1]) > 150)[0])

    def cue(key, word, start, end):
        return dict(
            id=key, text=word, start=start, end=end, x=750, y=250, font_id="demo-bold", size_px=64, origin="manual"
        )

    for first in words:
        path = export([vid("b", 0, 6)], [cue("word1", first, 1, 3), cue("word2", "IIII", 3, 5)])
        # Crop around the expected center at (540,320). Green is far from white.
        frames = decoded_rgb(path, "crop=360:160:360:240", (360, 160))
        for i, frame in enumerate(frames):
            white = frame.min(axis=2) > 190
            if i in (0, 5):
                assert not white.any()
                continue
            sig, (x0, y0, x1, y1) = glyph_signature(white)
            assert abs((x0 + x1) / 2 - 180) < 4 and abs((y0 + y1) / 2 - 80) < 5
            scores = [(sig & t).sum() / (sig | t).sum() for t in templates]
            expected = words.index(first) if i < 3 else 0
            assert np.argmax(scores) == expected and scores[expected] > 0.80
            print(f"Caption {words[expected]} at frame {i}, ROI {(x0, y0, x1, y1)}, mask IoU {scores[expected]:.4f}")


def test_source_clock_gain_reorder_silence_and_mute(fixture):
    export, *_ = fixture
    # The registered source plays 440 Hz then 1320 Hz. Play its high half
    # first, then a silent source, then the early half at reduced gain.
    path = export([vid("changing", 18, 27), vid("b", 0, 6), vid("changing", 0, 12, 500), vid("a", 2, 8, mute=True)])
    s = pcm(path)
    assert 33 * SPF <= len(s) < 33 * SPF + 1024  # AAC may pad last decoding block
    full = s[SPF : 8 * SPF]
    half = s[17 * SPF : 25 * SPF]
    gap = s[10 * SPF : 14 * SPF]
    muted = s[28 * SPF : 32 * SPF]
    assert abs(peak(full) - 1320) <= 4 and abs(peak(half) - 440) <= 4
    assert 0.47 < rms(half) / rms(full) < 0.53
    assert max(rms(gap), rms(muted)) < 0.0003
    # Locate signal edges using 120-sample windows = 2.5 ms. Allow two
    # windows for AAC ringing and window-boundary quantization.
    active = np.array([rms(s[j : j + 120]) > 0.01 for j in range(0, 33 * SPF, 120)])
    edges = (np.flatnonzero(active[1:] != active[:-1]) + 1) * 120
    for boundary in (9, 15, 27):
        assert np.min(abs(edges - boundary * SPF)) <= 240
    print(
        f"Linked source peaks {peak(full)}Hz then {peak(half)}Hz. RMS full,half,silent,muted:",
        *(round(rms(x), 7) for x in (full, half, gap, muted)),
        "audio edge samples:",
        edges.tolist(),
        "expected:",
        [9 * SPF, 15 * SPF, 27 * SPF],
    )


def test_music_mix_offset_gain_mute_and_exhaustion(fixture):
    export, *_ = fixture
    seq = [vid("a", 0, 12), vid("b", 0, 12), vid("a", 0, 12)]
    full = pcm(export(seq, music=("music", 0, 1000, False)))
    half = pcm(export(seq, music=("music", 0, 500, False)))
    mute = pcm(export(seq, music=("music", 0, 1000, True)))
    window = slice(2 * SPF, 10 * SPF)

    def amp(sig, freq):
        return tone_amplitude(sig[window], freq)

    assert amp(full, 880) > 0.04 and amp(full, 440) > 0.04
    assert 0.47 < amp(half, 880) / amp(full, 880) < 0.53
    assert amp(mute, 880) / amp(full, 880) < 0.005
    # Source remains at unity regardless of bed. amix automatic normalization
    # or accidental attenuation when a silent music lane is present must fail.
    assert 0.97 < amp(full, 440) / amp(mute, 440) < 1.03
    assert rms(full[17 * SPF : 22 * SPF]) < 0.0003
    assert abs(peak(full[26 * SPF : 33 * SPF]) - 440) < 5
    # Distinct source frequency halfway through the music independently proves
    # which PCM samples were selected, including offset and nonlooping tail.
    offset = pcm(export(seq, music=("tones", 12, 1000, False)))
    assert abs(peak(offset[500:4200]) - 880) <= 9
    assert abs(peak(offset[6 * SPF : 12 * SPF]) - 1760) <= 4
    assert rms(offset[20 * SPF : 23 * SPF]) < 0.0003
    print(
        "440+880Hz mixed amplitudes:",
        amp(full, 440),
        amp(full, 880),
        "half/muted music amplitudes:",
        amp(half, 880),
        amp(mute, 880),
        "exhausted bed RMS:",
        rms(full[17 * SPF : 22 * SPF]),
        "offset peaks:",
        peak(offset[500:4200]),
        peak(offset[6 * SPF : 12 * SPF]),
    )


def test_loud_mix_bounds_without_normalizing_unclipped_signal(fixture):
    export, media, scope, refs = fixture
    output = pcm(export([vid("a", 0, 12)], music=("loud", 0, 1000, False)))
    voice = pcm(media.resolve(scope, refs["a"]["id"], "normalized").path)
    music = pcm(media.resolve(scope, refs["loud"]["id"], "normalized").path)
    test_window = slice(3 * SPF, 9 * SPF)
    raw = voice[test_window] + music[test_window]
    measured = output[test_window]
    assert np.max(np.abs(raw)) > 1.04  # fixture genuinely tests clipping
    assert np.max(np.abs(measured)) < 1.08  # allow AAC reconstruction overshoot
    clipped = raw.clip(-1, 1)
    assert rms(measured - clipped) < 0.88 * rms(measured - raw)
    # The third harmonic created by the clamp separates actual clipping from
    # scaling the whole sine wave to fit. Allow lossy AAC amplitude error.
    expected_harmonic = tone_amplitude(clipped, 1320)
    actual_harmonic = tone_amplitude(measured, 1320)
    assert expected_harmonic > 0.01 and tone_amplitude(raw, 1320) < 0.001
    assert 0.80 < actual_harmonic / expected_harmonic < 1.20
    # A normalizing mix would approximately halve all samples, including
    # samples below the clipping threshold.
    in_range = np.abs(raw) < 0.8
    assert 0.92 < rms(measured[in_range]) / rms(raw[in_range]) < 1.08
    print(
        "Loud mix input peak, decoded peak, clipped RMS error, unclipped RMS error, measured/expected 1320Hz harmonic:",
        *(
            round(x, 6)
            for x in (
                np.max(abs(raw)),
                np.max(abs(measured)),
                rms(measured - clipped),
                rms(measured - raw),
                actual_harmonic,
                expected_harmonic,
            )
        ),
    )


def test_empty_snapshot_is_rejected(fixture):
    _, media, scope, _ = fixture
    with pytest.raises(projects.Problem, match="EMPTY_TIMELINE"):
        rendering.compile_manifest(media, scope, 1, "empty-job")


def test_short_source_audio_and_abrupt_join(fixture):
    export, service, scope, refs = fixture
    path = service.database.parent / "partial-audio.mov"
    # Forty picture frames. PCM stops after frame 18. Two 300 Hz sections
    # have opposite phase and ten whole cycles per video frame.
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=96x64:r=30:d=1.333334",
            "-f",
            "lavfi",
            "-i",
            r"aevalsrc=0.6*cos(2*PI*300*t)*if(lt(t\,0.3)\,1\,-1):s=48000:d=0.6",
            "-c:v",
            "libx264",
            "-c:a",
            "pcm_s16le",
            str(path),
        ],
        check=True,
    )
    with path.open("rb") as stream:
        refs["partial"] = service.ingest(scope, stream, path.name, "video", rights_confirmed=True).model_dump()
    output = export([vid("partial", 1, 7), vid("partial", 11, 26)])
    stream = pcm(output)
    assert probe(output)[0]["nb_read_frames"] == "21"
    assert 21 * SPF <= len(stream) < 21 * SPF + 1024
    join = 6 * SPF
    assert stream[join - 4 : join].mean() > 0.15 and stream[join : join + 4].mean() < -0.15
    assert rms(stream[8 * SPF : 12 * SPF]) > 0.15 and rms(stream[16 * SPF : 20 * SPF]) < 0.0003
    print(
        "Phase join sample step, decoded peak, samples >=1, padded RMS:",
        abs(stream[join] - stream[join - 1]),
        max(abs(stream)),
        sum(abs(stream) >= 1),
        rms(stream[16 * SPF : 20 * SPF]),
    )
