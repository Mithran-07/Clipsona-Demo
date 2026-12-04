# CP4-A editorial evaluation protocol

This protocol evaluates the local, deterministic V2 Studio. Keep three records for each scenario: the independent technical measurements, the human editorial review, and the time and intervention log. A technically valid export establishes playback and timeline integrity. A publishability judgment requires a person.

## Assemble a private dataset

Use an owner-only directory outside the Git checkout. Create one scenario directory with `references/`, `originals/`, `music/`, `exports/`, and `reviews/`. Keep the actual manifest at its root. Use one or two references, five to eight original clips and at most one music track for each real scenario. Prefer shorter trims that keep the combined inputs at or under 180 seconds. Analysis limits each item to 1,800 conform frames and the complete selection to 5,400 at 30 fps. First-cut output supports 1–900 frames. Use a 12–25 second target for these scenarios.

| Scenario | Brief and criteria to check | Example target and reference contrast |
|---|---|---|
| Product showcase | Open on the product in use, then show feature and detail. Check centered and off-center labels under mixed lighting. | 15 s. Compare rapid detail cuts with a slower reveal. |
| Travel or lifestyle montage | Establish place, then build from wide shots to activity and details. Include pans, a static shot and varied locations. | 20 s. Compare rapid transit montage with slower scenic pacing. |
| Talking head or educational | Keep complete thoughts and supporting B-roll. Check the hook, speech continuity, optional captions, and source audio. | 22 s. Compare brisk explained beats with a slower demonstration. |
| Food or local business | Show the finished result early and make preparation readable. Include close-ups, hands and indoor mixed lighting. | 15 s. Compare fast steps with a slower close-up-led reference. |
| Event highlight | Establish context, emphasize the key moment and close with a reaction. Include movement, a flash, and uneven audio where authorized. | 20 s. Compare rapid highlights with slower build and payoff. |

Accept self-recorded, licensed or explicitly supplied media only after checking local evaluation, editing and reviewer access permissions. Confirm permission for identifiable people and any music, logos or other protected material as applicable to the authorized use. Keep evidence references, license terms, attribution and any participant permissions in the private scenario directory. Rights to watch a public post do not establish permission to copy or edit it. Strip unnecessary location or device metadata if preparing an authorized proxy, and hash the actual bytes used. Keep filenames free of names or other personal details when practical.

Use [the manifest schema](editorial-manifest-v1.schema.json) and the [manifest template](EDITORIAL_MANIFEST_TEMPLATE.md). Standalone JSON Schema describes syntax. The runner also checks cross-field media counts, roles, selected reference, permissions, root containment, and checksums. The local app still validates codecs, conform and rights at intake. Use unique basenames so the captured Studio labels can be matched.

```sh
cd "$HOME/Projects/Clipsona-a202722.dYxFN3"
scenario=/absolute/private/path/to/scenario
.venv/bin/python scripts/editorial_evaluation.py inspect "$scenario/manifest.json" > "$scenario/reviews/input-probe.json"
shasum -a 256 contracts/timeline-v1/schema.json
```

The intake report supplies container duration, dimensions, average source frame rate and audio presence. Annotate lighting, camera motion, shot types and important subjects before generating edits. A variable average frame rate is metadata evidence only. Use FFprobe timestamp sequences when a scenario needs a VFR finding.

## Capture the actual Studio workflow

Create a fresh private run directory for each scenario or reference comparison. Stop existing local qualification servers first so ports 8000 and 5173 are available. Use the same absolute database path for pairing and API. Use these in separate terminals from the designated checkout.

```sh
export CUTBACK_V2_DB=/absolute/private/run/registry.sqlite
export CUTBACK_V2_CAPTION_FONT="$HOME/Library/Fonts/DejaVuSans-Bold.ttf"
export CUTBACK_MOCK=1 GEMINI_API_KEY='' SARVAM_API_KEY=''
make api-v2
```

```sh
make build-v2
make preview-v2
```

```sh
export CUTBACK_V2_DB=/absolute/private/run/registry.sqlite
make pair-v2
```

1. Open `http://127.0.0.1:5173/editor.html`. Pair and create a new project. Upload the inputs and confirm rights. Record each registered asset ID and basename from the upload response in the private run directory.
2. Select **Analysis** and assign the original/reference roles and optional music. Confirm rights and start local analysis. Review detected boundaries, pacing, visual measurements and any disagreement. Capture the completed AnalysisBundle from the local `GET /api/v2/workspaces/{w}/projects/{p}/analyses/{id}/bundle` response.
3. Match the manifest's target frames, single reference or blend, pace adjustment, source audio policy, optional music gain and offset, and opening caption. Enter the brief for review. Archive the first-cut proposal response and warnings before approval. For a contrast, generate both proposals from the same empty project, or create separate projects for exporting both.
4. Approve the intended proposal without changes and save the revision. Download the authoritative MP4 from **Exports**. Archive the corresponding saved TimelineV1 response from `.../versions/{revision}` or `.../timeline`, and the render status response. Repeat after human refinements, logging each intervention. Reopen the project and confirm the saved revision. Download the historical automatic export again if checking reproducibility.
5. Save only required JSON **response bodies** from browser Developer Tools, alongside the files. Avoid HAR exports that include session cookies or CSRF headers. Anonymous blind labels for human review should point to copies or a private mapping, with the original revision and digest preserved in the technical record.

```sh
run=/absolute/private/run
.venv/bin/python scripts/editorial_evaluation.py measure \
  "$scenario/manifest.json" "$run/bundle.json" "$run/automatic.json" "$run/automatic.mp4" \
  > "$run/automatic-metrics.json"
.venv/bin/python scripts/editorial_evaluation.py measure \
  "$scenario/manifest.json" "$run/bundle.json" "$run/refined.json" "$run/refined.mp4" \
  > "$run/refined-metrics.json"
.venv/bin/python scripts/editorial_evaluation.py compare "$run/automatic.json" "$run/refined.json" \
  > "$run/revision-delta.json"
```

## Interpret the measurements

| Measurement | Evidence and limits |
|---|---|
| Duration, picture and delivery | Independent FFprobe video decoding counts frames and checks resolution, average cadence and container duration. Compare with saved timeline and target. Inspect timestamp continuity separately when frame cadence is suspect. |
| Source validity, leakage and repetition | Reconstruct half-open source ranges from the saved TimelineV1 and AnalysisBundle source inventory. Match source original SHA-256 values to the local manifest. The runner reports invalid and unverified intervals separately, reference asset IDs, exact overlapping source frames and exact repeated intervals keyed by original hash. Reference labels must match, and uploaded reference digests should be checked against their private upload records since the bundle exposes their master digest. This does not identify a re-encoded reference or visually similar takes in exported pixels. |
| Pacing and coverage | Shot lengths, histogram, median, mean, cuts per ten seconds, absolute median error against the chosen or pooled pacing with the selected pace adjustment, and fraction of distinct original frames used. Report actual values even if shorter, rather than treating the target as observed. |
| Beat timing and sound | Compare timeline music offset and gain with the plan, and count cuts within two conform frames of detected-offset pulses when available. Independently decode stereo float samples for peak and samples at or above full scale. This is a sample measure, not intersample true peak, and it cannot isolate linked audio or the music bed. Audition source preservation, dialogue discontinuities, mix balance and synchronization against the originals, or use tuned synthetic tones to verify their contributions. |
| Captions | Check saved intervals and bounds. For real video inspect frames at cue start, last frame and immediately after end, plus readability and contrast. Static fixture-specific bright-ink oracles verify synthetic cues, while general text and visible cues require separate evidence. |
| Run latency and resource use | Log upload through registration, analysis submit through visible result and worker start/end if available, planning request/response, approval through program media readiness, rendering worker and click-to-download-ready, temporary-tree size, and sampled RSS. Report which phase clocks are combined or missing. Repeat from a fresh project. A process RSS sum includes shared pages and undercounts peaks between samples. |

Use `null` or a written reason when a metric is unavailable. Keep technical checks separate from [human editorial ratings](HUMAN_EDITORIAL_SCORECARD.md). Flag unexplained invalid intervals, reference leakage, decoded timeline frame mismatch, missing expected audio tracks and render or save failures. For an automatic edit, disclose target misses, unintended duplicate intervals or missing cue support. For a refined cut, distinguish intended changes from defects.

## Manual vs assisted editing time

Use the same brief, inputs, hardware and target quality for both workflows. Start from equivalent fresh projects and use different editors or counterbalance order to reduce learning effects. Do not include a project or media preparation step on only one side. Log media preparation separately. Use a monotonic timer for the following fields and a consistent definition of **usable draft** and **accepted final**. A blind reviewer should judge both cuts with the same acceptance criteria before claiming any time savings.

| Record | Manual A | Assisted B |
|---|---|---|
| Usable first draft time, s | Pending | Pending |
| Active editing time and total time to accepted final, s | Pending | Pending |
| Render time and waiting time, s | Pending | Pending |
| Actual manual operations including undone operations | Pending | Pending |
| Replaced clips, trims, reorder operations | Pending | Pending |
| Caption adds/edits/deletes and audio operations | Pending | Pending |
| Acceptance and any quality gap | Pending | Pending |

Log actions as they occur with timestamp, type, affected item, before/after revision and reason. The runner's comparison uses stable identities and saved-state differences. The number of clips whose relative position changed is a snapshot count. It cannot recover the number of drag actions, undone operations or human effort. Report actual elapsed time and paired differences; treat nonaccepted outputs as such.

## Synthetic reproducibility on the Mac

A synthetic manifest is generated with the numbered fixture originals, authored references and test tone music. This lane validates the instrumentation and editor wiring. It supplies no human quality or creator productivity scores.

```sh
make lint build build-v2
run=/absolute/private/new-benchmark-directory
.venv/bin/python scripts/editorial_fixture_benchmark.py "$run"
evidence=$(find "$run/repeat/evidence" -type d -name 'cp3c-browser-*')
.venv/bin/python scripts/editorial_evaluation.py measure "$run/fixture/manifest.json" \
  "$evidence/bundle.json" "$evidence/timeline-2.json" "$evidence/revision-2.mp4"
.venv/bin/python scripts/editorial_evaluation.py measure "$run/fixture/manifest.json" \
  "$evidence/bundle.json" "$evidence/timeline-9.json" "$evidence/revision-9.mp4"
.venv/bin/python scripts/editorial_evaluation.py compare "$evidence/timeline-2.json" "$evidence/timeline-9.json"
.venv/bin/python scripts/assistant_output_check.py "$evidence/revision-9.mp4" "$evidence/timeline-9.json"
```

The first and repeat runs use the existing production-browser assistant qualification with optional stage timing. Keep both evidence folders. They start fresh app, browser and SQLite registry processes. The operating system cache is not flushed, and the second run can benefit from warmed system caches. Use `profile.json` for timing and sampled resources, alongside the independent fixture oracles in the saved browser manifest.
