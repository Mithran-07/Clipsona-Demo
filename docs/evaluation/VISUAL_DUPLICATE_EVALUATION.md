# Visual equivalence and first-cut selection

The independently decoded remux has different container bytes and exactly the same picture and sound. CP4-A gave it a second place in the source pool. CP4-B1 keeps both registry records, exposes their relationship in Studio, and allocates one picture-frame budget.

## Identity and scope

Original-file SHA-256 remains the registry identity. The worker resolves each scoped original, checks its size and SHA-256, and reuses fingerprint results for identical bytes within that job. Method `original-framehash/1` separately probes stream color metadata and uses one local FFmpeg decode of the original for both picture and audio. Video uses native, unscaled 8-bit YUV planes, passthrough timing, no autorotation and SHA-256 for every frame. A second SHA-256 binds the ordered per-frame digests, sizes, relative PTS and durations as exact rationals, width, height, pixel format, sample aspect ratio, rotation, total span and stream color descriptors. First video PTS is the time origin. Registered decoded counts and video PTS must agree. Audio has its own digest over channel count, sample rate, ordered float32 PCM packet hashes, sizes and timing relative to the picture origin. A missing track has an explicit absence value. Different packet boundaries can prevent an audio match even when contiguous playback sounds the same.

The decoder accepts the same local formats, pixel and allocation limits as media intake. It returns at most 2 MiB of framehash text in 30 seconds, and the separate metadata probe returns at most 4 KiB in five seconds. Native inputs over 1,800 pictures or incomplete fingerprints yield unknown. Registry integrity failures still fail the job. Analysis uses the existing worker deadline. The stored values live in the authorized project bundle. Cross-project lookup is unavailable.

The 64 × 48 conform frames can merge distinct source pictures, and the 30 fps transform can drop or repeat native frames. A separate native decode avoids those collisions. Container-only hashes miss remuxes. Sparse or perceptual signatures can support a similarity hint but cannot establish full equality. Exactness here describes the decoded representation under the named method and the tested FFmpeg build. A change of decoder, color handling, timing interpretation or conform version requires requalification. Similar takes, partial overlaps and differences outside the supported representation require review.

## Policy and benchmark

Input selection order determines the representative of an interchangeable group. Selecting just a preferred original overrides that choice. With retained sound, alternate audio versions stay eligible, and consuming an interval consumes those picture positions across versions. Muting source audio permits a single visual representative. Range reservation is rechecked when compiling approval commands. Candidates retain their own registered identity, half-open clock and evidence. An exact reference/original byte match is rejected at submission. An exact visual alias fails analysis before a proposal can use it. Unknown identity is reported for review and never establishes equivalence.

| Pair relative to base | Independent relationship | CP4-B1 eligible sources, retain / mute | Studio or admission result |
|---|---|---:|---|
| Identical copy, different name | Equal bytes, frames and sound | 1 / 1 | Existing byte relationship plus visual group |
| MP4 remux | Different bytes, equal frames and sound | 1 / 1 | Visual group with matching audio |
| Lossy re-encode | Decoded pictures differ, audio matches | 2 / 2 | Both available |
| New tone | Pictures match, 440 vs 880 Hz | 2 / 1 | Audio difference disclosed |
| Audio removed | Pictures match, track absent on one | 2 / 1 | Audio difference disclosed |
| Crop | Shape and picture differ | 2 / 2 | Both available |
| Partial overlap | Exact contiguous subset, frames 8–23 | 2 / 2 | Manual overlap review |
| Similar framing | Same layout with changed color | 2 / 2 | Both available |
| Shorter | Exact initial 24 frames | 2 / 2 | Both available |
| Reordered | Full sequence reversed | 2 / 2 | Both available |
| Reference/original remux | Same decoded pictures across roles | No proposal | `REFERENCE_VISUAL_MATCH` |
| Malformed or unavailable | No verified sequence | No positive group | Malformed upload rejected, direct fingerprint unknown |

The CP4-A byte-only rule kept one representative of the byte copy and both registrations for each other source pair. Each equivalent 30-frame pair now supplies 30 unique picture positions even if both audio variants are eligible. Distinct pairs retain their combined supply. All successful previews compiled to valid commands and left the project at revision one. Repeated plans with the same inputs and proposal ID matched. Explicit selection of the alternate tone remained possible. All registered originals remained accessible.

The [fixture runner](../../scripts/visual_duplicate_benchmark.py) uses real ingestion, analysis, ranking and command compilation. An independent FFmpeg raw-plane and contiguous PCM reader checks each tiny authored file. It verifies the precise subsequences and reversal separately from the production fingerprint. The fixtures cover both flash-containing reference and original, insufficient supply, source choice, full groups and retained/muted audio. Near-duplicate scores and localization of shared subranges remain open. See the [checkpoint handover](../handovers/CP4-B1.md) for timings and reproduction.
