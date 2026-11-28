from cutback.config import get_settings
from cutback.media import probe
from cutback.pipeline.render import render
from cutback.schemas import Caption, CaptionStyle, EditPlan, Segment, StyleMatch


def test_render_output_shape(media_dir, tmp_path):
    beat = 0.5
    segs = [Segment(order=i + 1, clip=f"clip_0{i + 1}.mp4", **{"in": 0.2}, out=0.2 + 2 * beat,
                    on_beat=i * 2, reason="t", timeline_start=i * 2 * beat, beats=2) for i in range(4)]
    plan = EditPlan(music="loop_120.wav", bpm=120, total_sec=4.0, segments=segs,
                    captions=[Caption(text="Hello world", start=0, end=1.5)],
                    caption_style=CaptionStyle(style="short bold", position="center", per_10s=3),
                    style_match=StyleMatch(avg_shot_sec=1, cuts_on_beat_pct=100))
    out = render(plan, media_dir, media_dir / "music" / "loop_120.wav", tmp_path, tmp_path / "final.mp4",
                 get_settings())
    info = probe(out)
    assert (info.width, info.height) == (720, 1280)
    assert abs(info.duration - 4.0) < 0.15
    assert info.has_audio
