"""Authored scheduling constraints and an independent proposal/command audit on private synthetic data."""

import argparse
import hashlib
import importlib.util
import json
import statistics
import time
import tracemalloc
from collections import Counter
from dataclasses import dataclass, field
from itertools import accumulate
from pathlib import Path

from cutback.v2.analysis.contracts import AnalysisBundle
from cutback.v2.edit_commands import evaluate as execute
from cutback.v2.planning import planner
from cutback.v2.planning.contracts import Generate, Preferences
from cutback.v2.projects import Problem
from cutback.v2.timeline import MediaRef, empty_timeline

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = json.loads((ROOT / "contracts/analysis-v1/example.json").read_text())


@dataclass
class Case:
    name: str
    target: int
    cadence: tuple = (6,)
    sources: tuple = ((240,), (240,))
    options: dict = field(default_factory=dict)
    groups: tuple = ()
    audio: tuple = ()
    byte_copy: bool = False
    pulses: tuple = ()
    maximum: int | None = None


CASES = [
    Case("rapid", 360),
    Case("slow", 360, (30,)),
    Case("mixed", 91, (6, 23, 8)),
    Case("short", 3, (12,)),
    Case("long", 900, (6,), ((450,), (450,))),
    Case("nondivisible", 61, (15,)),
    Case("pressure", 360, (1,)),
    Case("single", 360, (6,), ((480,),)),
    Case("short_originals", 48, (30,), ((4,), (7,), (3,), (8,), (12,), (14,))),
    Case("short_supply", 80, (9,), ((15, 8), (16,)), maximum=39),
    Case("exact_pictures", 100, (9,), ((60,), (60,)), groups=(0, 0), maximum=60),
    Case("alternate_audio", 100, (9,), ((60,), (60,)), groups=(0, 0), audio=(True, False), maximum=60),
    Case("byte_copy", 100, (9,), ((60,), (60,)), groups=(0, 0), byte_copy=True, maximum=60),
    Case("overhead", 320, (4,), options={"include_music": True, "caption": "Title"}),
    Case("mute_gain", 360, (5,), options={"source_audio": "mute", "source_gain": 500}, audio=(True, True)),
    Case("tiny_tail", 31, (15,)),
    Case("conflict", 30, options={"align_pulses": True}),
    Case("fragmentation", 50, (6,), ((70,), (2,))),
    Case(
        "pulse",
        67,
        (15,),
        options={"include_music": True, "align_pulses": True, "music_offset": 4},
        pulses=(20, 35, 50, 65),
    ),
    Case("unknown_pulse", 67, (15,), options={"include_music": True, "align_pulses": True}),
    Case(
        "capacity_ceiling",
        900,
        (1,),
        ((1,) * 120, (1,) * 120),
        options={"caption": "Title", "source_gain": 500, "source_audio": "mute"},
        audio=(True, True),
        maximum=21,
    ),
    Case(
        "unequal_cost",
        180,
        (2,),
        ((1,) * 60, (2,) * 60),
        options={"source_gain": 500},
        audio=(True, False),
        maximum=122,
    ),
    Case("balanced", 360, (6,), options={"preferred_hold_frames": 24}),
    Case("stress", 900, (1,), tuple((1,) * 240 for _ in range(8)), maximum=64),
]


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def fixture(case):
    import copy

    raw = copy.deepcopy(TEMPLATE)
    ref = raw["profile"]["references"][0]
    rid = ref["metadata"]["id"]
    ref["boundaries"] = [0, *accumulate(case.cadence[:-1])]
    ref["metadata"]["frame_count"] = sum(case.cadence)
    ref["duration_seconds"] = sum(case.cadence) / 30
    ref["pacing"].update(
        durations=list(case.cadence),
        shot_count=len(case.cadence),
        mean_frames=statistics.mean(case.cadence),
        median_frames=statistics.median(case.cadence),
        std_frames=statistics.pstdev(case.cadence),
        cuts_per_10s=(len(case.cadence) - 1) * 300 / sum(case.cadence),
    )
    reference_ev = dict(
        raw["evidence"][0],
        id="ref_pace",
        asset_id=rid,
        src_out=sum(case.cadence),
        observation="pacing",
        values={"shot_lengths": list(case.cadence)},
    )
    ref["evidence_ids"] = ["ref_pace"]
    raw["profile"].update(
        references=[ref],
        reference_ids=[rid],
        evidence_ids=["ref_pace"],
        pacing=ref["pacing"],
        disagreements=[],
        reference_digests=raw["profile"]["reference_digests"][:1],
    )
    raw["inputs"].update(references=[rid], sources=[], speech_provider="none", semantic_provider="none")
    template = raw["sources"][1]
    raw["sources"] = []
    raw["evidence"] = [reference_ev, *[e for e in TEMPLATE["evidence"] if e["asset_id"] == raw["music"]["asset_id"]]]
    raw["music"].update(beat_frames=list(case.pulses), timing_origin="detected" if case.pulses else "unknown")
    for i, lengths in enumerate(case.sources):
        source = copy.deepcopy(template)
        aid = f"original_{i}"
        audio = case.audio[i] if case.audio else False
        group = case.groups[i] if case.groups else i
        source["metadata"].update(id=aid, label=aid, has_audio=audio, frame_count=sum(lengths))
        picture = digest(f"picture {group}")
        source.update(
            original_sha256=digest("copy" if case.byte_copy else aid),
            duration_seconds=sum(lengths) / 30,
            boundaries=[0, *accumulate(lengths[:-1])],
            evidence_ids=[],
            candidates=[],
        )

        def record(name, a, b, values, config=None, *, source=source, aid=aid):
            eid = f"{aid}_{name}_{a}"
            raw["evidence"].append(
                dict(
                    reference_ev,
                    id=eid,
                    asset_id=aid,
                    src_in=a,
                    src_out=b,
                    observation=name,
                    configuration=config or {},
                    values=values,
                    origin="measured",
                )
            )
            source["evidence_ids"].append(eid)
            return eid

        record(
            "decoded_identity",
            0,
            sum(lengths),
            {"picture": picture, "audio": digest(aid) if audio else "absent"},
            {"method": "original-framehash/1"},
        )
        for start, length in zip(source["boundaries"], lengths, strict=True):
            eid = record("shot_visual", start, start + length, source["visual"])
            source["candidates"].append(
                dict(
                    template["candidates"][0],
                    id=f"{aid}_shot_{start}",
                    asset_id=aid,
                    src_in=start,
                    src_out=start + length,
                    duration_frames=length,
                    has_audio=audio,
                    evidence_ids=[eid],
                    semantic=[],
                    speech_segments=[],
                )
            )
        raw["inputs"]["sources"].append(aid)
        raw["sources"].append(source)
    return AnalysisBundle.model_validate(raw)


def authored_maximum(case):
    """Independent oracle for the table's aligned partitions: enumerate every affordable count per price."""
    capacity = 64 - bool(case.options.get("caption")) - bool(case.options.get("include_music"))
    prices = {}
    partitions = {}
    for i, lengths in enumerate(case.sources):
        picture = case.groups[i] if case.groups else i
        assert partitions.setdefault(picture, lengths) == lengths
        audio = bool(case.audio and case.audio[i])
        price = 1 + audio * (
            int(case.options.get("source_audio") == "mute") + int(case.options.get("source_gain", 1000) != 1000)
        )
        for j, length in enumerate(lengths):
            key = picture, j, length
            prices[key] = min(prices.get(key, price), price)
    # For a fixed number at one price, longest complete disjoint ranges maximize coverage.
    best = [0] * (capacity + 1)
    for price in sorted(set(prices.values())):
        lengths = sorted((k[2] for k, v in prices.items() if v == price), reverse=True)
        totals = [0, *accumulate(lengths[: capacity // price])]
        best = [
            max(total + best[b - n * price] for n, total in enumerate(totals) if n * price <= b)
            for b in range(capacity + 1)
        ]
    return min(best[-1], case.target)


def check_execution(bundle, packet, proposal):
    base = empty_timeline(bundle.workspace_id, bundle.project_id, bundle.profile.created_at)
    catalog = {s.metadata.id: s.metadata for s in bundle.sources}
    if proposal.music:
        m = bundle.music
        catalog[m.asset_id] = MediaRef(
            id=m.asset_id,
            kind="music",
            label="pulse",
            registry_version=1,
            frame_count=round(m.duration_seconds * 30),
            has_audio=True,
            width=None,
            height=None,
        )
    doc = execute(base, packet, catalog)
    assert base.revision == 1 and not base.sequence and not base.captions and base.music is None
    assert doc.music == proposal.music
    for segment, shot in zip(doc.sequence, proposal.decisions, strict=True):
        assert (segment.asset_id, segment.src_in, segment.src_out, segment.start, segment.end, segment.audio) == (
            shot.asset_id,
            shot.src_in,
            shot.src_out,
            shot.start,
            shot.end,
            shot.audio,
        )
    assert [cue.text for cue in doc.captions] == ([proposal.preferences.caption] if proposal.caption else [])
    if proposal.caption:
        assert (doc.captions[0].start, doc.captions[0].end) == (0, min(90, proposal.actual_frames))
    if proposal.music:
        assert (doc.music.gain_milli, doc.music.src_in, doc.music.mute) == (
            proposal.preferences.music_gain,
            proposal.preferences.music_offset,
            False,
        )


def evaluate(case, module=planner, *, baseline=False, profile=False):
    b = fixture(case)
    options = dict(case.options)
    if baseline:
        options.pop("preferred_hold_frames", None)
    p = Preferences(duration_frames=case.target, **options)
    req = Generate(analysis_id="authored", bundle_id=b.bundle_id, base_revision=1, preferences=p)
    start = time.perf_counter()
    try:
        proposal = module.plan(b, req, "review")
    except Problem as e:
        assert case.name == "conflict" and e.code == "MUSIC_REQUIRED"
        return {"error": e.code}
    assert case.name != "conflict", "conflicting inputs unexpectedly generated a proposal"
    latency = 1000 * (time.perf_counter() - start)
    if profile:
        tracemalloc.start()
    try:
        assert module.plan(b, req, "review") == proposal
        peak = tracemalloc.get_traced_memory()[1] if profile else None
    finally:
        if profile:
            tracemalloc.stop()
    packet = module.transaction(b, proposal)
    check_execution(b, packet, proposal)
    evidence = {e.id: e for e in b.evidence}
    seen, asset_seen, lengths, deviations = set(), set(), [], []
    pos = cost = adjacent = 0
    previous = None
    for i, d in enumerate(proposal.decisions):
        idx = b.inputs.sources.index(d.asset_id)
        assert d.asset_id not in b.inputs.references
        c = b.candidate(d.asset_id, d.candidate_id)
        n = d.src_out - d.src_in
        assert 0 <= c.src_in <= d.src_in < d.src_out <= c.src_out <= sum(case.sources[idx])
        assert d.start == pos and d.end == pos + n and set(d.evidence_ids) & set(c.evidence_ids)
        assert set(d.evidence_ids) <= evidence.keys()
        assert all(evidence[e].asset_id == d.asset_id for e in c.evidence_ids)
        group = case.groups[idx] if case.groups else idx
        clock = {(group, j) for j in range(d.src_in, d.src_out)}
        assert not seen & clock
        seen.update(clock)
        asset_seen.update((idx, j) for j in range(d.src_in, d.src_out))
        assert d.audio.mute == (c.has_audio and p.source_audio == "mute")
        assert d.audio.gain_milli == (p.source_gain if c.has_audio else 1000)
        cost += 1 + int(d.audio.mute) + int(d.audio.gain_milli != 1000)
        adjacent += int(bool(previous and previous.candidate_id == d.candidate_id and previous.src_out == d.src_in))
        lengths.append(n)
        deviations.append(abs(n - case.cadence[i % len(case.cadence)]))
        pos = d.end
        previous = d
    cost += int(bool(p.caption)) + int(p.include_music)
    assert cost == len(packet.commands) <= 64 and pos == proposal.actual_frames <= case.target
    expected_supply = sum(
        dict((case.groups[i] if case.groups else i, sum(s)) for i, s in enumerate(case.sources)).values()
    )
    assert proposal.available_frames == expected_supply
    expected = case.maximum if case.maximum is not None else case.target
    assert authored_maximum(case) == expected
    if not baseline:
        assert pos == expected, (case.name, pos, expected)
        if pos < min(expected_supply, case.target):
            assert any("Command capacity" in w for w in proposal.warnings)
        if expected_supply < case.target:
            assert any("unique eligible frames" in w for w in proposal.warnings)
    pulse_distances = (
        [
            min(abs(d.end - (beat - p.music_offset)) for beat in case.pulses if beat >= p.music_offset)
            for d in proposal.decisions[:-1]
            if d.end + p.music_offset < b.music.duration_seconds * 30
        ]
        if case.pulses
        else None
    )
    if not baseline and pulse_distances is not None:
        assert proposal.aligned_cuts == sum(distance <= 2 for distance in pulse_distances)
    return dict(
        remaining_unique_frames=expected_supply - pos,
        source_frames={
            s.metadata.label: sum(d.end - d.start for d in proposal.decisions if d.asset_id == s.metadata.id)
            for s in b.sources
        },
        target=case.target,
        actual=pos,
        error=case.target - pos,
        labeled_maximum=expected,
        shots=len(lengths),
        median=statistics.median(lengths),
        mean=statistics.mean(lengths),
        distribution=dict(Counter(lengths)),
        mean_reference_deviation=statistics.mean(deviations),
        commands=cost,
        unused_commands=64 - cost,
        unique_coverage=len(seen) / expected_supply,
        repeated_source_frames=pos - len(asset_seen),
        repeated_picture_frames=pos - len(seen),
        invalid_bounds=0,
        reference_leakage=0,
        contiguous_same_candidate=adjacent,
        pulse_distances=pulse_distances,
        planning_ms=latency,
        traced_peak_bytes=peak,
        warnings=proposal.warnings,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-module", type=Path)
    args = parser.parse_args()
    module = planner
    if args.baseline_module:
        spec = importlib.util.spec_from_file_location("cutback.v2.planning.planner_b1", args.baseline_module)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    print(
        json.dumps(
            {case.name: evaluate(case, module, baseline=bool(args.baseline_module), profile=True) for case in CASES},
            indent=2,
        )
    )
