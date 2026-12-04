"""Deterministic, bounded scheduling over disjoint ranges of eligible conform footage."""

from itertools import zip_longest
from math import ceil

from pydantic import ValidationError

from .. import edit_contract as cmd
from ..analysis.equivalence import identities
from ..projects import Problem
from ..timeline import Audio, Music
from .allocation import capacity_ranges, shot_cost
from .contracts import Decision, EditorialIntent, Proposal


def reference_set(bundle, p):
    refs = bundle.profile.references
    if p.reference_id:
        if p.blend:
            raise Problem(422, "CHOOSE_ONE_PACING_POLICY")
        for r in refs:
            if r.metadata.id == p.reference_id:
                return [r]
        raise Problem(422, "REFERENCE_NOT_IN_BUNDLE")
    if bundle.profile.disagreements and not p.blend:
        raise Problem(422, "REFERENCE_CHOICE_REQUIRED")
    return refs


def music_for(bundle, p):
    if not p.include_music:
        if p.music_offset or p.align_pulses:
            raise Problem(422, "MUSIC_REQUIRED")
        return None, []
    m = bundle.music
    if not m or p.music_offset >= ceil(m.duration_seconds * 30):
        raise Problem(422, "MUSIC_OR_OFFSET_UNAVAILABLE")
    pulses = (
        [f - p.music_offset for f in m.beat_frames if p.music_offset <= f < ceil(m.duration_seconds * 30)]
        if m.timing_origin == "detected" and p.music_gain
        else []
    )
    return Music(asset_id=m.asset_id, src_in=p.music_offset, gain_milli=p.music_gain, mute=False), pulses


def unique_sources(bundle, source_audio="retain"):
    """First eligible selected source represents each interchangeable group."""
    signatures = identities(bundle)
    originals, groups = set(), set()
    for source in bundle.sources:
        if source.original_sha256 in originals:
            continue
        originals.add(source.original_sha256)
        signature = signatures.get(source.metadata.id)
        if signature:
            key = (signature["picture"], signature["audio"] if source_audio == "retain" else None)
            if key in groups:
                continue
            groups.add(key)
        yield source


def visual_keys(bundle):
    signatures = identities(bundle)
    return {s.metadata.id: signatures.get(s.metadata.id, {}).get("picture", s.original_sha256) for s in bundle.sources}


def reserve(pool, keys, picture, start, end):
    """Consume a half-open picture range across every eligible audio version."""
    remaining = []
    for item in pool:
        candidate, left, right, score, priority = item
        if keys[candidate.asset_id] != picture or right <= start or left >= end:
            remaining.append(item)
            continue
        if left < start:
            remaining.append((candidate, left, start, score, priority))
        if right > end:
            remaining.append((candidate, end, right, score, priority))
    return remaining


def checked_intent(provider, bundle, p, sources):
    raw = provider.suggest(bundle.model_copy(deep=True), p.model_copy(deep=True))
    intent = EditorialIntent.model_validate(raw.model_dump() if isinstance(raw, EditorialIntent) else raw)
    if intent.caption not in (None, p.caption) or intent.source_audio not in (None, p.source_audio):
        raise ValueError("provider audio or caption conflicts with creator preferences")
    eligible = {s.metadata.id for s in sources}
    ids = set()
    for pick in intent.ordered:
        c = bundle.candidate(pick.asset_id, pick.candidate_id)
        if (
            c.id in ids
            or c.asset_id not in eligible
            or not c.src_in <= pick.src_in < pick.src_out <= c.src_out
            or not set(pick.evidence_ids) <= set(c.evidence_ids)
        ):
            raise ValueError("ineligible candidate range or evidence")
        ids.add(c.id)
    return intent


def plan(bundle, request, proposal_id, provider=None):
    p = request.preferences
    if bundle.bundle_id != request.bundle_id:
        raise Problem(422, "ANALYSIS_BUNDLE_MISMATCH")
    refs = reference_set(bundle, p)
    durations = [n for group in zip_longest(*(r.pacing.durations for r in refs)) for n in group if n is not None]
    ref_motion = sum(r.visual.motion_mad * r.metadata.frame_count for r in refs) / sum(
        r.metadata.frame_count for r in refs
    )
    ref_light = sum(r.visual.brightness_mean * r.metadata.frame_count for r in refs) / sum(
        r.metadata.frame_count for r in refs
    )
    sources = list(unique_sources(bundle, p.source_audio))
    warnings = []
    origin = "deterministic"
    hints = {}
    if provider:
        try:
            intent = checked_intent(provider, bundle, p, sources)
            hints = {pick.candidate_id: (i, pick) for i, pick in enumerate(intent.ordered)}
            origin = "mock_assisted"
        except (ValidationError, ValueError, TimeoutError) as exc:
            if isinstance(exc, ValidationError):
                issue = exc.errors(include_input=False)[0]
                reason = f"invalid structured response: {issue['type']}"
            elif isinstance(exc, TimeoutError):
                reason = "provider timeout"
            else:
                reason = "invalid candidate, range, evidence or creator preference"
            warnings.append(f"Optional fixture intent rejected ({reason}). Used deterministic ranking.")
    music, pulses = music_for(bundle, p)
    if music and p.align_pulses and not music.gain_milli:
        warnings.append("Music gain is zero. Used reference pacing.")
    elif music and p.align_pulses and not pulses:
        warnings.append("No reliable pulses after the music offset. Used reference pacing.")
    if any(s.transcript and s.transcript.origin == "mocked" for s in sources):
        warnings.append("Fixture transcripts excluded from cut and caption decisions.")
    if len({s.original_sha256 for s in bundle.sources}) != len(bundle.sources):
        warnings.append("Byte-identical original footage excluded.")
    if len(sources) < len({s.original_sha256 for s in bundle.sources}):
        warnings.append(
            "Exact decoded picture duplicates share one representative under the selected source-audio preference."
        )
    pool = []
    for source in sources:
        for c in source.candidates:
            hint = hints.get(c.id)
            start, end = (hint[1].src_in, hint[1].src_out) if hint else (c.src_in, c.src_out)
            v = c.visual
            active = sum(max(0, min(end, a.src_out) - max(start, a.src_in)) for a in source.audio_activity) / (
                end - start
            )
            score = (
                0.25 * (1 - min(1, abs(v.motion_mad - ref_motion) / 64))
                + 0.20 * (1 - abs(v.brightness_mean - ref_light) / 255)
                + 0.10 * min(1, v.sharpness_laplacian_variance / 1000)
                + 0.05 * (active if p.source_audio == "retain" else 0)
            )
            pool.append((c, start, end, score, hint[0] if hint else 99))
    keys = visual_keys(bundle)
    # At most MAX_TOTAL frame positions across the admitted selection, including hinted subranges.
    available = len({(keys[c.asset_id], f) for c, start, end, _, _ in pool for f in range(start, end)})
    if len({keys[s.metadata.id] for s in sources}) < len(sources):
        warnings.append("Matching pictures share one frame budget. Audio versions remain eligible on unused ranges.")
    goal = min(available, p.duration_frames)
    if goal < p.duration_frames:
        warnings.append(f"Only {available} unique eligible frames. Review the shorter draft.")
    factor = {"reference": 1, "faster": 0.75, "slower": 1.5}[p.pace]
    budget = 64 - int(bool(music)) - int(bool(p.caption))

    def schedule(pool, hold, reserved=False, wider=False):
        remaining = budget
        pos = 0
        used = {}
        decisions = []
        reserved_cost = sum(shot_cost(item[0], p) for item in pool) if reserved else 0
        pacing_evidence = [
            next(e.id for e in bundle.evidence if e.asset_id == r.metadata.id and e.observation == "pacing")
            for r in refs
        ]
        while pos < goal and pool and remaining:
            desired = max(1, hold, round(durations[len(decisions) % len(durations)] * factor))

            def rank(entry, desired=desired):
                c, start, end, score, priority = entry
                match = min(1, (end - start) / desired)
                return (
                    priority,
                    c.asset_id == (decisions[-1].asset_id if decisions else None),
                    c.id == (decisions[-1].candidate_id if decisions else None),
                    -round(score + 0.4 * match, 6),
                    used.get(c.id, 0),
                    c.asset_id,
                    c.src_in,
                    c.id,
                )

            idx = min(range(len(pool)), key=lambda i: rank(pool[i]))
            c, start, end, score, priority = pool[idx]
            cost = shot_cost(c, p)
            if cost > remaining:
                break
            remaining -= cost
            cap = min(end - start, goal - pos)
            # A split inside the sole remaining continuous shot would create an invisible cut.
            length = min(desired, cap) if len(pool) > 1 else cap
            nominal = length
            # Longer holds can tolerate up to four frames of displacement.
            radius = max(2, min(4, desired // 6)) if wider else 2
            if len(pool) > 1 and p.align_pulses and pulses and pos + length < goal:
                beat = min(
                    (
                        b
                        for b in pulses
                        if pos < b <= pos + cap
                        and abs(b - (pos + length)) <= radius
                        and (not wider or b == pos + length or goal - b > 2)
                    ),
                    default=None,
                    key=lambda b: (abs(b - (pos + length)), b),
                )
                if beat is not None:
                    length = beat - pos
            if hold and 0 < goal - pos - length <= min(2, desired // 2) and cap == goal - pos:
                length = cap
            if reserved:
                # Splitting a reserved span spends an extra clip and its audio operations.
                # Leave enough commands for every other selected interval.
                if length < end - start and remaining < reserved_cost:
                    length = cap
                if length == end - start:
                    reserved_cost -= cost
            evidence = [*c.evidence_ids[:2], *pacing_evidence]
            if music and p.align_pulses and pulses:
                evidence.extend(bundle.music.evidence_ids[:1])
            reason = (
                f"Planned hold {desired} frames. Selected {length} available frames "
                f"with measured motion {c.visual.motion_mad:.1f} and brightness {c.visual.brightness_mean:.1f}."
            )
            if length != nominal and pos + length in pulses and p.align_pulses:
                reason += f" Moved the cut by {length - nominal:+d} frames to a detected pulse."
            if c.id in hints:
                suggestion = hints[c.id][1]
                reason += f" Fixture intent: {suggestion.explanation}."
                evidence = list(dict.fromkeys([*evidence, *suggestion.evidence_ids]))
            decisions.append(
                Decision(
                    id=f"shot_{len(decisions) + 1}",
                    asset_id=c.asset_id,
                    candidate_id=c.id,
                    src_in=start,
                    src_out=start + length,
                    start=pos,
                    end=pos + length,
                    audio=Audio(
                        mute=c.has_audio and p.source_audio == "mute", gain_milli=p.source_gain if c.has_audio else 1000
                    ),
                    evidence_ids=evidence,
                    reason=reason,
                )
            )
            pos += length
            used[c.id] = used.get(c.id, 0) + length
            pool = reserve(pool, keys, keys[c.asset_id], start, start + length)
        return decisions, pos

    preferred = p.preferred_hold_frames or 0
    decisions, pos = schedule(pool, preferred)
    if p.align_pulses and pulses and max(preferred, round(max(durations) * factor)) >= 18:
        alternative, coverage = schedule(pool, preferred, wider=True)

        def pulse_matches(shots):
            return sum(
                any(abs(d.end - beat) <= 2 for beat in pulses if beat < shots[-1].end)
                for d in shots[:-1]
                if d.end + music.src_in < bundle.music.duration_seconds * 30
            )

        if coverage == goal and pulse_matches(alternative) > pulse_matches(decisions):
            decisions, pos = alternative, coverage
    if pos < goal:
        high_cost = max(shot_cost(item[0], p) for item in pool)
        hold = max(preferred, ceil(goal / (budget // high_cost)))
        # Even the cheapest, longest clips cannot beat this optimistic capacity bound.
        bound = min(goal, sum(sorted((b - a for _, a, b, _, _ in pool), reverse=True)[:budget]))
        if pos < bound:
            alternate, frames = schedule(pool, hold)
            if frames > pos:
                decisions, pos = alternate, frames
            if pos < bound:
                ranges = capacity_ranges(pool, keys, p, budget, goal)
                alternate, frames = schedule(ranges, hold, reserved=True)
                if frames > pos:
                    decisions, pos = alternate, frames
        warnings.append(
            "Reference or preferred holds competed with the command budget. Duration takes priority within eligible ranges."
        )
    if pos < goal:
        warnings.append(
            "Command capacity limits this draft: each eligible interval needs its own clip command and requested audio operations."
        )
    if music:
        active = min(pos, ceil(bundle.music.duration_seconds * 30) - music.src_in) if music.gain_milli else 0
        warnings.append(
            f"Music offset {music.src_in} frames. Audible bed covers {active} frames. "
            f"Pulse evidence: {bundle.music.timing_origin}."
        )
    intervals = {s.metadata.id: s.audio_activity for s in sources}

    def active_edge(shot, frame):
        return (
            not shot.audio.mute
            and shot.audio.gain_milli > 0
            and any(span.src_in <= frame < span.src_out for span in intervals[shot.asset_id])
        )

    active_joins = sum(
        active_edge(left, left.src_out - 1) and active_edge(right, right.src_in)
        for left, right in zip(decisions, decisions[1:], strict=False)
        if left.asset_id != right.asset_id or left.src_out != right.src_in
    )
    if active_joins:
        warnings.append(f"Review {active_joins} audio joins with measured source activity on both sides.")
    if music and pos + music.src_in > ceil(bundle.music.duration_seconds * 30):
        warnings.append("Music ends before the last frame. The remaining bed is silent.")
    if any(d.end - d.start != max(1, round(durations[i % len(durations)] * factor)) for i, d in enumerate(decisions)):
        warnings.append(
            "Shot lengths reflect selected holds, available ranges, duration and any active pulse alignment."
        )
    unsupported = (
        ["Free-text brief retained for review. Only structured editing preferences were applied."]
        if p.creative_brief or bundle.inputs.creative_brief
        else []
    )
    caption = (
        cmd.AddCaption(
            type="AddCaption",
            id="title",
            text=p.caption,
            start=0,
            end=min(90, pos),
            x=500,
            y=750,
            font_id="demo-bold",
            size_px=48,
        )
        if p.caption
        else None
    )
    return Proposal(
        proposal_id=proposal_id,
        workspace_id=bundle.workspace_id,
        project_id=bundle.project_id,
        analysis_id=request.analysis_id,
        bundle_id=bundle.bundle_id,
        profile_id=bundle.profile.profile_id,
        pipeline=bundle.profile.pipeline,
        base_revision=request.base_revision,
        preferences=p,
        analysis_brief=bundle.inputs.creative_brief,
        planner=origin,
        actual_frames=pos,
        available_frames=available,
        decisions=decisions,
        music=music,
        caption=caption,
        warnings=warnings,
        unsupported=unsupported,
        aligned_cuts=sum(
            any(abs(d.end - b) <= 2 for b in pulses if b < pos)
            for d in decisions[:-1]
            if d.end + music.src_in < ceil(bundle.music.duration_seconds * 30)
        )
        if any(b < pos for b in pulses)
        else None,
    )


def transaction(bundle, proposal):
    """Resolve all planner picks again and compile only the supported CP2-A instructions."""
    seq = []
    ranges = {}
    keys = visual_keys(bundle)
    pos = 0
    eligible = {s.metadata.id for s in unique_sources(bundle, proposal.preferences.source_audio)}
    prefs = proposal.preferences
    refs = reference_set(bundle, prefs)
    music, _ = music_for(bundle, prefs)
    if (
        (proposal.workspace_id, proposal.project_id, proposal.bundle_id, proposal.profile_id, proposal.pipeline)
        != (
            bundle.workspace_id,
            bundle.project_id,
            bundle.bundle_id,
            bundle.profile.profile_id,
            bundle.profile.pipeline,
        )
        or proposal.music != music
        or proposal.actual_frames > prefs.duration_frames
        or len({d.id for d in proposal.decisions}) != len(proposal.decisions)
    ):
        raise Problem(422, "INVALID_FIRST_CUT_BINDING")
    if (proposal.caption.text if proposal.caption else "") != prefs.caption:
        raise Problem(422, "INVALID_FIRST_CUT_CAPTION")
    context_evidence = {
        e.id for e in bundle.evidence if e.observation == "pacing" and e.asset_id in {r.metadata.id for r in refs}
    }
    if music and prefs.align_pulses:
        context_evidence.update(bundle.music.evidence_ids)
    for i, d in enumerate(proposal.decisions):
        c = bundle.candidate(d.asset_id, d.candidate_id)
        seen = ranges.setdefault(keys[c.asset_id], [])
        valid = set(c.evidence_ids) & set(d.evidence_ids)
        if (
            d.asset_id not in eligible
            or not c.src_in <= d.src_in < d.src_out <= c.src_out
            or d.start != pos
            or d.end != pos + d.src_out - d.src_in
            or any(a < d.src_out and d.src_in < b for a, b in seen)
            or not set(d.evidence_ids) <= set(c.evidence_ids) | context_evidence
            or d.audio
            != Audio(
                mute=c.has_audio and prefs.source_audio == "mute", gain_milli=prefs.source_gain if c.has_audio else 1000
            )
            or not valid
        ):
            raise Problem(422, "INVALID_FIRST_CUT")
        seen.append((d.src_in, d.src_out))
        pos = d.end
        seq.append(cmd.AddClip(type="AddClip", id=d.id, asset_id=d.asset_id, at=i, src_in=d.src_in, src_out=d.src_out))
        if d.audio.mute:
            seq.append(cmd.SetClipMute(type="SetClipMute", id=d.id, mute=True))
        if d.audio.gain_milli != 1000:
            seq.append(cmd.SetClipGain(type="SetClipGain", id=d.id, gain_milli=d.audio.gain_milli))
    if pos != proposal.actual_frames:
        raise Problem(422, "INVALID_FIRST_CUT_DURATION")
    if proposal.music:
        seq.append(cmd.SetMusic(type="SetMusic", **proposal.music.model_dump()))
    if proposal.caption:
        seq.append(proposal.caption)
    return cmd.EditTransaction(
        contract_version=1, operation_id=proposal.proposal_id, base_revision=proposal.base_revision, commands=seq
    )
