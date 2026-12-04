"""Analyze project-owned masters and aggregate evidence without publishing revisions."""

import hashlib
import time
from threading import Event

import numpy as np

from .. import projects, store
from ..assets.service import MediaService
from ..projects import Problem
from . import contracts as c
from . import equivalence, measure
from .providers import Budget, FixtureProvider, FixtureSpeech, ProviderError, SemanticRequest, interpret, transcript


def identity(*parts):
    return store.digest(store.canonical(parts))


def inventory(media, scope, inputs):
    ids = inputs.references + inputs.sources + ([inputs.music] if inputs.music else [])
    media.check_ai_inputs(scope, ids)
    items = {}
    for aid in ids:
        with store.transaction(media.database) as db:
            ref = projects.asset(db, scope.workspace, scope.project, aid)
        m = media.metadata(scope, aid)
        if not m.get("rights_confirmed") or (m["workspace_id"], m["project_id"], m["asset_id"]) != (
            scope.workspace,
            scope.project,
            aid,
        ):
            raise Problem(403, "ANALYSIS_RIGHTS_REQUIRED")
        if ref.kind != ("music" if aid == inputs.music else "video"):
            raise Problem(422, "ANALYSIS_ROLE_MISMATCH")
        if ref.frame_count > c.MAX_FRAMES:
            raise Problem(413, "ANALYSIS_DURATION_LIMIT")
        items[aid] = (ref, m)
    reference_hashes = {items[aid][1]["original_sha256"] for aid in inputs.references}
    if any(items[aid][1]["original_sha256"] in reference_hashes for aid in inputs.sources):
        raise Problem(422, "REFERENCE_SELECTED_AS_SOURCE")
    if sum(ref.frame_count for ref, _ in items.values()) > c.MAX_TOTAL:
        raise Problem(413, "ANALYSIS_DURATION_LIMIT")
    return items


def fingerprint(scope, inputs, items):
    return identity(
        scope.workspace,
        scope.project,
        c.VERSION,
        c.POLICY,
        1,
        inputs.model_dump(),
        [
            (r.model_dump(), m["transform"], m["derivative_identity"], m["normalized"]["sha256"])
            for r, m in items.values()
        ],
    )


def analyze(database, scope, inputs, expected_key, stage, *, provider=None):
    media = MediaService(database)
    items = inventory(media, scope, inputs)
    key = fingerprint(scope, inputs, items)
    if key != expected_key:
        raise Problem(409, "ANALYSIS_INPUT_CHANGED")
    evidence, refs, sources, warnings = [], [], [], []
    music = None
    budget = Budget(time.monotonic() + 90, 64, Event())

    decoded = {}
    visual_groups = {}
    reference_pictures = set()
    for aid, (ref, meta) in items.items():
        role = "references" if aid in inputs.references else "music" if aid == inputs.music else "sources"
        stage(role)
        path = media.resolve(scope, aid, "normalized")
        master = meta["normalized"]["sha256"]
        if path.path.is_symlink() or path.size != meta["normalized"]["bytes"]:
            raise Problem(409, "ANALYSIS_MASTER_MISMATCH")
        with path.path.open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != master:
                raise Problem(409, "ANALYSIS_MASTER_MISMATCH")
        count = ref.frame_count
        ids = []

        def record(label, start, end, origin, values, config, warning=None, *, aid=aid, master=master, ids=ids):
            eid = identity(aid, master, c.VERSION, label, start, end, config)
            evidence.append(
                c.Evidence(
                    id=eid,
                    asset_id=aid,
                    src_in=start,
                    src_out=end,
                    analyzer="conform_features",
                    observation=label,
                    origin=origin,
                    values=values,
                    configuration=config,
                    warning=warning,
                )
            )
            ids.append(eid)
            return eid

        sound = measure.audio(path.path, count) if ref.has_audio else None
        seconds = count / 30
        if role == "music":
            seconds = meta["normalized"]["audio"]["decoded_samples"] / 48000
        rhythm = None
        if role != "sources" and sound is not None:
            rhythm = measure.rhythm(sound[: round(seconds * measure.RATE)], seconds)
            record(
                "pulse",
                0,
                count,
                "heuristic",
                {
                    "beat_frames": rhythm.beat_frames,
                    "onset_frames": rhythm.onset_frames,
                    "estimated_bpm": rhythm.tempo_bpm or "unknown",
                    "rms": rhythm.rms,
                    "duration_seconds": seconds,
                },
                {"sample_rate": measure.RATE, "hop_samples": measure.HOP, "method": "adaptive-rms-periodicity/1"},
                "Onset peaks are proxies for a musical pulse",
            )
        if role == "music":
            music = c.MusicAnalysis(**rhythm.model_dump(), asset_id=aid, master_sha256=master, evidence_ids=ids)
            continue
        original = media.resolve(scope, aid, "source")
        if original.path.is_symlink() or original.size != meta["original_bytes"]:
            raise Problem(409, "ANALYSIS_ORIGINAL_MISMATCH")
        sha = meta["original_sha256"]
        with original.path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
                raise Problem(409, "ANALYSIS_ORIGINAL_MISMATCH")
        if sha not in decoded:
            decoded[sha] = equivalence.frame_identity(original.path, meta["original"])
        signature = decoded[sha]
        if signature is None:
            warnings.append(f"{ref.label}: exact picture and audio comparison unavailable. Review possible overlaps.")
        else:
            record("decoded_identity", 0, count, "measured", signature, {"method": equivalence.METHOD})
            picture = signature["picture"]
            if role == "references":
                reference_pictures.add(picture)
            elif picture in reference_pictures:
                raise Problem(422, "REFERENCE_VISUAL_MATCH")
            else:
                visual_groups.setdefault(picture, []).append((ref, signature["audio"]))

        rgb = measure.images(path.path, ref)
        starts, visual = measure.measures(rgb, inputs.scene_threshold)
        del rgb
        spans = list(zip(starts, starts[1:] + [count], strict=True))
        full = visual(0, count)
        boundary = record(
            "scene_partition",
            0,
            count,
            "heuristic",
            {"starts": starts},
            {
                "threshold_rgb_mad": inputs.scene_threshold,
                "width": measure.WIDTH,
                "height": measure.HEIGHT,
                "transient_policy": "exposure-return/1",
            },
            "Brief uniform exposure returns may include intentional inserts. Motion can resemble a cut.",
        )
        record("visual", 0, count, "measured", full.model_dump(), {"sampling": "all conform frames at 64x48"})
        if role == "references":
            pace = measure.pacing([b - a for a, b in spans])
            aligned = None
            if rhythm and rhythm.beat_frames:
                aligned = sum(any(abs(cut - beat) <= 2 for beat in rhythm.beat_frames) for cut in starts[1:])
            record(
                "pacing",
                0,
                count,
                "measured",
                {
                    "shot_lengths": pace.durations,
                    "cuts_per_10s": pace.cuts_per_10s,
                    "cuts_near_beats": aligned if aligned is not None else "unknown",
                },
                {"beat_tolerance_frames": 2},
                "Statistics conditional on detected shot boundaries",
            )
            refs.append(
                c.ReferenceObservation(
                    metadata=ref,
                    master_sha256=master,
                    duration_seconds=seconds,
                    boundaries=starts,
                    pacing=pace,
                    visual=full,
                    rhythm=rhythm,
                    cuts_near_beats=aligned,
                    evidence_ids=ids,
                )
            )
            continue
        activity = measure.activity(sound, count) if sound is not None else []
        record(
            "audio_activity",
            0,
            count,
            "measured",
            {
                "starts": [i.src_in for i in activity],
                "ends": [i.src_out for i in activity],
                "audio_present": int(ref.has_audio),
            },
            {"min_frame_rms": 0.01, "sample_rate": measure.RATE},
        )
        shots, local_warnings = [], []
        speech = None
        speech_evidence = None
        if inputs.speech_provider == "fixture" and ref.has_audio:
            try:
                speech = transcript(ref, FixtureSpeech(activity).transcribe(aid, budget))
                speech_evidence = record(
                    "transcript",
                    0,
                    count,
                    "mocked",
                    {"segments": len(speech.segments)},
                    {"provider": "fixture", "timing": "synthetic ms"},
                )
            except ProviderError as exc:
                local_warnings.append(f"Optional transcript unavailable ({exc.code})")
        for a, b in spans:
            v = visual(a, b)
            ev = record(
                "shot_visual", a, b, "measured", v.model_dump(), {"sampling": "64x48", "motion": "within interval"}
            )
            shot_ids = [boundary, ev]
            associated = (
                [i for i, seg in enumerate(speech.segments) if seg.src_in < b and seg.src_out > a] if speech else []
            )
            if associated:
                shot_ids.append(speech_evidence)
            semantic = []
            if inputs.semantic_provider == "fixture":
                cfg = {"provider": "fixture", "capability": "description"}
                eid = identity(aid, master, c.VERSION, "semantic", a, b, cfg)
                req = SemanticRequest(asset_id=aid, src_in=a, src_out=b, capability="description", evidence_id=eid)
                try:
                    note = interpret(provider or FixtureProvider(), req, budget)
                    semantic = [note]
                    shot_ids.append(record("semantic", a, b, note.origin, {"text": note.text}, cfg))
                except ProviderError as exc:
                    warning = f"Optional description unavailable ({exc.code})"
                    if warning not in local_warnings:
                        local_warnings.append(warning)
            shots.append(
                c.CandidateShot(
                    id=identity(aid, ref.registry_version, master, c.VERSION, a, b),
                    asset_id=aid,
                    registry_version=ref.registry_version,
                    src_in=a,
                    src_out=b,
                    duration_frames=b - a,
                    visual=v,
                    has_audio=ref.has_audio,
                    speech_segments=associated,
                    semantic=semantic,
                    evidence_ids=shot_ids,
                )
            )
        sources.append(
            c.MediaIntelligenceRecord(
                metadata=ref,
                master_sha256=master,
                original_sha256=meta["original_sha256"],
                derivative_identity=meta["derivative_identity"],
                duration_seconds=count / 30,
                orientation="square"
                if ref.width == ref.height
                else "landscape"
                if ref.width > ref.height
                else "portrait",
                boundaries=starts,
                visual=full,
                candidates=shots,
                audio_activity=activity,
                transcript=speech,
                exact_duplicate_sources=[],
                evidence_ids=ids,
                unavailable=[
                    "recognized_speech",
                    "inferred_semantics",
                    "narrative_role",
                    "b_roll",
                    "repeated_take",
                    "near_duplicate",
                ],
                warnings=local_warnings,
            )
        )
        warnings.extend(f"{aid}: {w}" for w in local_warnings)
    stage("aggregation")
    for group in visual_groups.values():
        if len(group) > 1:
            names = ", ".join(f"{ref.label} ({ref.id})" for ref, _ in group)
            audio_note = (
                "Source audio differs or is absent on some versions. Retain audio to keep the alternatives."
                if len({audio for _, audio in group}) > 1
                else "Audio matches, including track absence."
            )
            warnings.append(
                f"Exact decoded pictures: {names}. {audio_note} Select only the preferred original to override."
            )
    for s in sources:
        s.exact_duplicate_sources = [
            o.metadata.id for o in sources if o.metadata.id != s.metadata.id and o.original_sha256 == s.original_sha256
        ]
    digests = [identity(r.model_dump()) for r in refs]
    lengths = [n for r in refs for n in r.pacing.durations]
    medians = [r.pacing.median_frames for r in refs]
    spread = max(medians) - min(medians)
    conflicts = ["Reference median shot durations differ by at least 2×"] if max(medians) >= 2 * min(medians) else []
    # For visual summaries each frame carries equal weight. Percentiles summarize per-reference percentiles.
    weighted = {
        k: float(np.average([getattr(r.visual, k) for r in refs], weights=[r.metadata.frame_count for r in refs]))
        for k in c.Visual.model_fields
    }
    profile = c.EditingStyleProfile(
        profile_id=identity(scope.workspace, scope.project, digests, c.POLICY),
        workspace_id=scope.workspace,
        project_id=scope.project,
        created_at=store.stamp(),
        reference_ids=inputs.references,
        reference_digests=digests,
        references=refs,
        pacing=measure.pacing(lengths, len(refs)),
        visual=c.Visual(**weighted),
        median_spread_frames=spread,
        disagreements=conflicts,
        evidence_ids=[i for r in refs for i in r.evidence_ids],
        quality="All conform frames measured at 64×48. Pacing depends on detected boundaries.",
        unknown=[
            "caption_style",
            "typography",
            "transitions",
            "opening_hook",
            "narrative",
            "semantic_style",
            "subject_framing",
        ],
    )
    return c.AnalysisBundle(
        bundle_id=key,
        workspace_id=scope.workspace,
        project_id=scope.project,
        inputs=inputs,
        profile=profile,
        sources=sources,
        music=music,
        evidence=evidence,
        warnings=warnings + conflicts,
        limits={
            "max_frames_per_asset": c.MAX_FRAMES,
            "max_total_frames": c.MAX_TOTAL,
            "max_references": 3,
            "max_sources": 8,
        },
    )
