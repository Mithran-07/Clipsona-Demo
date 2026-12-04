"""Compare offset-aware cuts while applying the independent CP4-B2 capacity and command oracle."""

import argparse
import importlib.util
import json
from pathlib import Path

from cutback.v2.planning import planner
from shot_scheduling_benchmark import Case, evaluate


def cases():
    pulses = tuple(range(8, 120, 15))
    for name, cadence, options in [
        ("rapid", (6,), {}),
        ("slow", (30,), {}),
        ("mixed", (6, 27, 14), {}),
        ("longer-hold", (6,), {"preferred_hold_frames": 27}),
        ("offset", (27,), {"music_offset": 5}),
        ("caption", (27,), {"caption": "Opening"}),
        ("pressure", (1,), {"source_gain": 500}),
    ]:
        yield Case(
            name,
            360,
            cadence,
            options=dict(include_music=True, align_pulses=True, **options),
            pulses=pulses,
            audio=(True, True),
        )
    for name, lengths, groups, maximum in [
        ("exhausted", ((19,), (23,)), (), 42),
        ("alternate-sound", ((46,), (46,)), (0, 0), 46),
    ]:
        yield Case(
            name,
            90,
            (27,),
            lengths,
            options=dict(include_music=True, align_pulses=True),
            pulses=pulses,
            groups=groups,
            audio=(True, False),
            maximum=maximum,
        )
    yield Case("unavailable", 130, (27,), options=dict(include_music=True, align_pulses=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--planner-file", type=Path)
    args = parser.parse_args()
    module = planner
    if args.planner_file:
        spec = importlib.util.spec_from_file_location("cutback.v2.planning.archived", args.planner_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    print(json.dumps({c.name: evaluate(c, module, profile=True) for c in cases()}, indent=2))
