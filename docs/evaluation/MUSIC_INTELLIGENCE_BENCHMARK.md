# Music intelligence on authored PCM

Twelve periodic synthetic inputs contain 154 labeled pulses. CP4-B2 matched 133 of them (86.4%). CP4-B3 matched 154 (100%), emitted no extra periodic pulses and placed every matched pulse within 7.0 ms of its label. The improvement came from two fixtures. Each had 14 events.

| Fixture | Baseline | Candidate |
|---|---|---|
| Weak pulses, amplitude 0.004 | No tempo, 0/14 matches | 120 BPM, 14/14 |
| Alternating 0.6 and 0.035 amplitude | 60 BPM, 7/14 matches | 120 BPM, 14/14 |
| Regular 60, 90, 120, 150, 180 BPM | All events matched. Maximum tempo error 1.82 BPM | All events matched. Maximum tempo error 0.095 BPM |
| Offset sequence, leading/trailing silence, four-second bed, 44.1 kHz stereo opposition, 16 kHz mono | All events matched | All events matched |
| Irregular, syncopated, accelerating, short, constant tone, silence and seeded noise | Zero steady-pulse classifications across seven controls | Zero across seven. Constant tone and noise each produced a single onset candidate |
| Missing file, malformed bytes | FFmpeg rejected both | FFmpeg rejected both |

## Labels and scoring

The fixture author writes pulse times to a source sample clock before encoding PCM. Regular events start at 0.25 seconds. Separate fixtures vary the offset, level, interval, input clock and channels. The generator specifies an expected tempo only for steady cases. The scorer matches each observed time to one unused authored event within 35 ms. Precision divides matches by observations. Recall divides matches by authored events. An empty denominator is unavailable. The private JSON retains onset scores, pulse scores, individual positions, timing errors, tempo errors, reliability, repeat equality and three stage latencies for each input. Fixtures use a fixed noise seed. [Fixture and scorer](../../scripts/music_intelligence_benchmark.py)

## Detector and reliability

The previous rule used positive changes in 10 ms stereo RMS with a fixed minimum threshold of 0.012 or 18% of the largest change. It discarded the quiet accents in the alternating input. The new detector keeps the 12 kHz clock and 120 ms minimum separation. It requires both height and prominence above the largest of 0.0003, 1.5% of the largest rise, or the median rise plus six times the median absolute envelope change. Stereo power preserves the opposite-phase fixture. Source time is hop index × 0.01 seconds. Frame reporting rounds to the nearest conform frame.

The steady classifier requires at least four observations in an input of at least two seconds, a median interval of 0.25–1.5 seconds and every interval within 18% of the median. Accepted observations retain their measured positions. Tempo now uses the total elapsed span divided by the number of gaps, reducing quantization error. Ambiguous cases retain onset evidence, empty pulse arrays and an unknown tempo. Pulse interpretation remains heuristic. The benchmark covers acoustic timing. Downbeats, genre, musical phrases and listener preference require other evidence. [Detector](../../backend/cutback/v2/analysis/measure.py)

## Timeline measurement

The evaluator intersects the timeline with the half-open music region after subtracting the source offset. Mute and zero gain produce zero active frames. A missing matching duration yields an unknown region. Both report detected agreement and independently labeled agreement, each with its own unmatched count. Cuts at exhaustion are outside even when the preceding pulse is within tolerance. Alignment is unavailable without an applicable region or supporting evidence. A silence between individual pulses inside a playing track still belongs to the active bed.

The 360-frame slow export has 11 internal cuts. Three occur inside its 120-frame bed, eight at or after exhaustion. The former editorial result was 0/11. The corrected result is 0/3 for both the detected and authored pulse lists. The first-cut evaluator had filtered the numerator by duration but lacked the complete denominator. Studio now displays the active-cut denominator. Both evaluators accept an optional JSON array of source-relative frame labels through `--truth`. [Shared evaluator](../../scripts/music_alignment.py)

## Scheduling under constraints

For enabled alignment and sufficiently long holds the scheduler compares two feasible schedules. One uses the existing two-frame radius. The second uses a radius up to four frames, at most one sixth of the desired hold above the original radius floor, and avoids creating a one- or two-frame tail by a wider snap. It chooses the alternative only if it reaches the available target and increases the number of active cuts within two frames of a pulse. Both schedules use the same source pool, cost, evidence, picture reservation and gain/mute rules. CP4-B2 recovery remains available on shortfall. The score is a count of close cuts. It does not establish a globally optimal or preferred edit.

| Authored case | Aligned before | Aligned after | Frames after |
|---|---:|---:|---:|
| Rapid / slow | 4 / 0 | 4 / 0 | 360 each |
| Mixed cadence | 3 | 5 | 360 |
| 27-frame preferred hold | 1 | 4 | 360 |
| Five-frame music offset | 1 | 2 | 360 |
| Caption overhead | 1 | 4 | 360 |
| Command pressure | 2 | 2 | 360 |
| Exhausted source | 1 | 1 | 42 |
| Equivalent pictures with alternate sound | 0 | 1 | 46 |
| Unknown pulses | Unavailable | Unavailable | 130 |

The 27-frame hold fixture has authored accents at frames 8, 23, 38 and every 15 thereafter through 113. A legal 23–31 frame hold can reach alternating accents. Four exact matches at 23, 53, 83 and 113 exhaust that opportunity. The new browser workflow checks those four boundaries before approval. The independent command and range oracle runs on every benchmark case. [Scheduling benchmark](../../scripts/rhythmic_scheduling_benchmark.py) · [Handover and reproduction](../handovers/CP4-B3.md)
