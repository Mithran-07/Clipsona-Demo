"""Evaluation on the half-open audible bed, using source-relative 30 fps labels."""

from math import ceil


def alignment(cuts, frames, lane, evidence, truth=None):
    active = 0
    offset = 0
    detected = None
    if lane and not lane["mute"] and lane["gain_milli"]:
        if evidence and lane["asset_id"] == evidence["asset_id"]:
            offset = lane["src_in"]
            active = max(0, min(frames, ceil(evidence["duration_seconds"] * 30) - offset))
            if evidence["timing_origin"] == "detected":
                detected = evidence["beat_frames"]
        else:
            active = None
    eligible = [] if active is None else [cut for cut in cuts if 0 < cut < active]

    def count(labels, require_observation=False):
        if not active or labels is None:
            return None
        positions = [frame - offset for frame in labels if offset <= frame < offset + active]
        if require_observation and not positions:
            return None
        return sum(any(abs(cut - frame) <= 2 for frame in positions) for cut in eligible)

    hits = count(detected, require_observation=True)
    ground = count(truth)
    return dict(
        total_cuts=len(cuts),
        active_frames=active,
        active_cuts=len(eligible) if active is not None else None,
        outside_cuts=len(cuts) - len(eligible) if active is not None else None,
        near_detected=hits,
        without_detected=len(eligible) - hits if hits is not None else None,
        near_authored=ground,
        without_authored=len(eligible) - ground if ground is not None else None,
    )
