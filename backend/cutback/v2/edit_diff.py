"""Net creative and derived changes between two timelines, independent of envelopes."""


def diff(before, after):
    old = {s.id: s for s in before.sequence}
    new = {s.id: s for s in after.sequence}
    previous_order = [key for key in old if key in new]
    current_order = [key for key in new if key in old]
    old_cues = {c.id: c for c in before.captions}
    new_cues = {c.id: c for c in after.captions}

    def fields(item, keys):
        return {key: getattr(item, key) for key in keys}

    def change(a, b):
        return {"before": a.model_dump() if a else None, "after": b.model_dump() if b else None}

    def clip_fields(keys):
        return {
            i: {"before": fields(old[i], keys), "after": fields(new[i], keys)}
            for i in current_order
            if fields(old[i], keys) != fields(new[i], keys)
        }

    return {
        "added_clips": [i for i in new if i not in old],
        "removed_clips": [i for i in old if i not in new],
        "source_ranges": clip_fields(("asset_id", "src_in", "src_out")),
        "reorder": {"before": previous_order, "after": current_order} if previous_order != current_order else None,
        "positions": clip_fields(("start", "end")),
        "clip_audio": {i: change(old[i].audio, new[i].audio) for i in current_order if old[i].audio != new[i].audio},
        "captions": {
            i: change(old_cues.get(i), new_cues.get(i))
            for i in sorted(old_cues.keys() | new_cues.keys())
            if old_cues.get(i) != new_cues.get(i)
        },
        "music": change(before.music, after.music) if before.music != after.music else None,
        "duration": {"before": before.sequence[-1].end if old else 0, "after": after.sequence[-1].end if new else 0},
    }
