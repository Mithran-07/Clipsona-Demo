# CP4-B2 shot scheduling benchmark

The duration-aware scheduler recovered five avoidable shortfalls and kept the qualified 60-shot rapid and 12-shot slow controls. The table uses the preserved CP4-B1 results and candidate runs on the same authored inputs. The balanced row uses the same rapid reference with the new 24-frame preference enabled only on the candidate.

| Scenario | Requested | CP4-B1 | CP4-B2 | Independent maximum¹ | Commands used | Shortfall reason | Verdict |
|---|---:|---:|---:|---:|---:|---|---|
| rapid | 360 | 360 | 360 | 360 | 60 | Target reached | PASS |
| slow | 360 | 360 | 360 | 360 | 12 | Target reached | PASS |
| mixed | 91 | 91 | 91 | 91 | 8 | Target reached | PASS |
| short | 3 | 3 | 3 | 3 | 1 | Target reached | PASS |
| long | 900 | 384 | 900 | 900 | 60 | Target reached | PASS |
| nondivisible | 61 | 61 | 61 | 61 | 5 | Target reached | PASS |
| pressure | 360 | 64 | 360 | 360 | 60 | Target reached | PASS |
| single | 360 | 360 | 360 | 360 | 1 | Target reached | PASS |
| short_originals | 48 | 48 | 48 | 48 | 6 | Target reached | PASS |
| short_supply | 80 | 39 | 39 | 39 | 5 | 39 unique frames supplied | PASS |
| exact_pictures | 100 | 60 | 60 | 60 | 1 | One 60-frame picture sequence | PASS |
| alternate_audio | 100 | 60 | 60 | 60 | 7 | Two audio choices share 60 picture frames | PASS |
| byte_copy | 100 | 60 | 60 | 60 | 1 | One 60-frame original | PASS |
| overhead | 320 | 248 | 320 | 320 | 55 | Target reached | PASS |
| mute_gain | 360 | 105 | 360 | 360 | 60 | Target reached | PASS |
| tiny_tail | 31 | 31 | 31 | 31 | 3 | Target reached | PASS |
| conflict | 30 | Rejected | Rejected | No valid proposal | 0 | Pulse alignment requested without music | PASS |
| fragmentation | 50 | 50 | 50 | 50 | 3 | Target reached | PASS |
| pulse | 67 | 67 | 67 | 67 | 6 | Target reached | PASS |
| unknown_pulse | 67 | 67 | 67 | 67 | 6 | Target reached | PASS |
| capacity_ceiling | 900 | 21 | 21 | 21 | 64 | 63 clip commands after caption, three per one-frame shot | PASS |
| unequal_cost | 180 | 65 | 122 | 122 | 64 | 60 silent pairs plus two gain-adjusted singletons exhaust 64 commands | PASS |
| balanced | 360 | 360 | 360 | 360 | 15 | Target reached | PASS |
| stress | 900 | 64 | 64 | 64 | 64 | 64 one-frame candidate ranges fit | PASS |

¹ Maximum requested frames achievable given the authored picture ranges, audio requirements, fixed operations and 64-command cap. The table's independent oracle deduplicates identical picture partitions, chooses the least legal price for each interchangeable span, sorts by length within each price class and enumerates affordable counts for each class. For each fixed count, the longest available ranges maximize coverage. The final span may be trimmed to the target. These fixtures have aligned partitions across versions. A separate exhaustive subset search compares the production recovery calculation on 100 seeded tiny examples with arbitrary overlapping intervals and budgets of 1–7. It enumerates every positive subrange and checks disjoint positions and actual audio cost. These results establish the claims for the stated inputs.

## What changed

* The 900-frame rapid case formerly spent all 64 commands on six-frame shots. The candidate delivers 60 shots with a 15-frame median. The 360-frame extreme-rapid case now uses 60 shots with a six-frame median. Music and caption overhead leaves 62 slots for clips. The overhead case uses 53 of those slots. Mute plus non-unity gain costs three commands per audio clip. Twenty 18-frame shots reach 360 frames with 60 commands.
* In the unequal-cost fixture, the original diversity rule alternated assets even though the two-frame silent intervals cost one command each and the one-frame audio intervals cost two. The candidate uses all 60 silent intervals (120 frames) and two one-frame audio intervals with their required gain. That is 62 decisions and 64 commands. A third audio frame would cost two more. Duration takes priority over equal exposure for the two sources.
* In the pure balanced control, the median hold changes from six to 24, and 15 shots reach 360 frames. With a preferred 15-frame hold and a 31-frame request, the candidate can use 15 and 16. The default preserves the feasible historical cut pattern. When only four- and five-frame originals are available, the preferred 24-frame hold still allows both.
* All 23 successful authored cases produced the same decisions on repeat. The independent checks found zero invalid ranges, repeated source or picture positions, reference frames, and adjacent same-candidate contiguous fragments. The executor produced the reviewed sequence, source audio, caption interval and music settings. Unavailable pulses caused a disclosed cadence fallback. The conflict case returned `MUSIC_REQUIRED`.
* Every successful row records actual target error, shot histogram, median and mean hold, mean absolute deviation from the authored cadence, used and unused commands, remaining unique footage, coverage, repetition, evidence validity, per-source frames, active-bed pulse distances, planning latency and traced peak bytes in the private JSON. Tracing runs separately from latency measurement. Reference deviation is descriptive and carries no creator preference score.

## Mechanism and alternatives

The historical scheduler interleaves reference shot lengths across selected references, scales by 0.75, 1 or 1.5, rounds to an integer and clamps to one frame. Conflicting reference rates require a selection or blend. Ranking considers optional authorized fixture hints, immediate asset and candidate repetition, duration fit, motion, brightness, sharpness and audio activity. The cursor advances through the chosen evidence range and spends matching positions across visual equivalents. An offset-adjusted reliable pulse within two frames may move a cut within the source range and target. A sole remaining range can run through to the target.

CP4-B2 retains that first pass when it already reaches the available target. The optional creator hold raises the preferred duration on that pass. On shortfall, the planner budgets one command for music and one for a caption when requested. Every shot needs AddClip, plus gain and/or mute only for applicable audio. It tries a longer preferred length using remaining shot capacity and the highest applicable per-clip cost. An optimistic sum of the longest affordable-count ranges avoids further search when even cost-free audio operations could not improve the result.

When heterogeneous costs or short ranges defeat that pass, a bounded dynamic program searches the unique picture clocks. For each command allowance and endpoint it can skip that position or take a suffix of an eligible interval, adding prior coverage before the suffix. Extending a chosen interval to its right edge can displace only already-covered pictures of a later overlapping interval; the later interval can start at the new boundary. Each chosen span has a witness back to its source and cost. The ranked allocation can split a recovered span only when it can still afford the other reserved ranges. It keeps the best feasible duration found, clips to the requested end, and discloses budget and cadence conflicts.

The search uses at most 64 capacity layers, 5,400 admitted conform positions and at most 1,920 source candidates. Per layer it visits the clock and candidate positions; summed input range length is bounded by the admitted frames. Scores use unsigned 16-bit storage; witness choices are kept only at candidate ends. There is no unbounded search in production. An exhaustive solver is restricted to tiny tests. A beam or generalized optimizer would add tuning and could drop feasible solutions. A greedy longest-first policy alone disregards audio prices. Global minimum holds and blanket post-edit coalescing would discard legitimate rapid edits or evidence boundaries. The implementation avoids unnecessary sole-range splits, preserves intentional cuts and never rewrites an approved revision.

See the [handover](../handovers/CP4-B2.md) for measured Mac performance, commands, integration and export checks. [Benchmark](../../scripts/shot_scheduling_benchmark.py) · [Independent feasibility tests](../../backend/tests/test_shot_scheduling.py)
