# Cutback: future scope

Cutback today learns a creator's editing style from 1–3 reference reels and turns 5–10 raw clips into a finished 9:16 reel. The reel is cut on the beat, captioned, voiced, and shown next to the reference with a style-match checklist.

This document covers what comes next. Phases are ordered by what has to be proven first. Market and pricing figures come from the Brand Cut AI commercial report (28 November 2026). They are **scenario estimates, not measured demand**.

## Where the MVP stops today

These are the limits the next phases address.

| Area | Today | Why it matters |
|---|---|---|
| Output | A finished MP4 only | Editors can't fix one bad cut without rebuilding the reel. |
| Source audio | Dropped; the reel carries music plus the voiceover | Dialogue-led and natural-sound reels aren't possible. |
| Pacing | Every cut snaps to whole beats on a fixed grid | Scene-led moments can feel mechanical. |
| Style memory | Learned again on every upload | A client's style isn't saved, versioned or approved. |
| Brand rules | None beyond the learned style | Product names, safe areas and end cards aren't checked. |
| Voiceover | English, one voice, one take for the whole reel | Lines don't land on specific shots; no Indian-language voiceover yet. |
| Captions | Generic bold text in three positions | No brand fonts, animations or platform safe-area checks. |
| Storage and privacy | Local project folders, no accounts; live mode sends footage to Gemini and Sarvam | Agencies need access control, deletion and clear data terms. |
| Scale | One job at a time per server, about a minute for 8 clips | Fine for a demo, not for an agency's weekly batch. |
| Evidence | Tested on synthetic sample media | There's no benchmark on real agency footage yet. |

## Phase 1: Pilot-ready

The goal is something an agency editor can use alongside Premiere Pro on a real client job.

1. **Editable timeline handoff.** Export Premiere Pro XML with each cut's source in/out points, caption and music tracks, so the editor relinks and finishes in their own tool. Test relinking at 25 and 30 fps. DaVinci Resolve (FCPXML or EDL) follows if pilots ask for it.
2. **Three client rules with pass/fail checks.**
   - Exact product names in captions.
   - Captions inside each platform's 9:16 safe area.
   - A required end card or logo.

   Each failure is flagged with a timestamp and can be overridden by a person.
3. **Saved style profiles.** Store a profile per creator or client, let the editor review and approve what was learned, and version it, so the next upload reuses it without re-learning.
4. **Keep the clips' own sound.** Optionally mix the original audio under the music, so natural sound isn't lost.
5. **Measure the pilot.** Log correction minutes, cuts kept, drafts accepted and time to the first client-ready draft, against the agency's baseline.

## Phase 2: Retained agency product

- **Workspaces and access.** Accounts, separate workspaces per client, deletion and retention controls, an audit log and plain data-handling terms.
- **Throughput.** A job queue with background workers, parallel jobs, cloud storage for footage and outputs, and live progress pushed to the dashboard instead of polling.
- **Refinement loop.** Lock cuts you like, swap a clip, lengthen or shorten a shot, and regenerate only the part that changed.
- **Variants.** Several drafts per upload, for example against two references or two music tracks.
- **Usage metering.** Count accepted exports against a monthly quota, with clear rules for retries and failed renders.

## Phase 3: Smarter edits

- **Adaptive pacing.** Combine the beat grid with motion and scene changes, cut on musical phrases, and hold shots when the footage asks for it.
- **Richer style learning.** Learn more from the references: transitions, speed ramps, punch-in zooms, colour grade, text animation and sound effects.
- **Learning from corrections.** Feed editors' changes back into the client's profile, with consent, so the same fix isn't needed twice.
- **Music.** Integrate a licensed music library, pick tracks by mood as well as tempo, and duck the music around speech using its separate stems.

## Phase 4: Speech and Indian languages

- **Dialogue-led reels.** Transcribe speech, cut on sentence boundaries, remove fillers and keep the speaker in sync.
- **Tamil-English and other Indian languages.** Captions and voiceovers in Sarvam's 11 languages, a per-client glossary for product names, and correct Tamil font rendering.
- **Line-synced voiceover.** Split the script into lines pinned to shots, and offer per-brand voices, including consented voice cloning.

## Integrations

- **Review tools.** Send drafts to Frame.io-style review and pull comments back as fixes, instead of replacing the review step.
- **Brand kits.** Upload logos, fonts and colours once per client.
- **Publishing.** Export platform-ready files for Instagram Reels and YouTube Shorts, and later direct scheduling. The MVP deliberately avoids connecting to Instagram.

## Business path

| Item | Plan |
|---|---|
| First customer | Chennai agencies producing recurring music-led product and lifestyle reels, with a Premiere editor and permission to use their footage |
| Positioning | A rough-cut and brand-check assistant that works alongside the editor's own tool, not a replacement for it |
| Market (scenario) | Base-case agency TAM of ₹720 crore a year (₹240–2,100 crore range); Chennai SAM about ₹54 lakh |
| Year-one goal | 8 paying Chennai agencies, about ₹5.76 lakh exit ARR |
| Pricing tests | ₹4,999 fixed pilot for five drafts, then ₹5,999 a month for 30 accepted exports |
| Validation | Interview 5 agency owners and 5 editors, run 3 timed comparisons, make 5 priced offers, win 2 paid pilots |
| Benchmark against | Dollop, Shorty, Engrama, Broll, OrionEdits, and OpusClip AI Producer once dialogue is supported |
| Before launch | A formal name and trademark review: other video products already use the Cutback and ClipSona names |

## How each phase is judged

| Phase | It worked if… |
|---|---|
| 1. Pilot-ready | The XML imports and relinks cleanly on real client projects, and the three checks catch real misses without many false alarms. |
| 2. Retained | At least two agencies renew at the test price, and the cost per accepted reel leaves a margin. |
| 3. Smarter edits | Editors keep more of the draft's cuts and spend fewer minutes correcting, in blind comparisons. |
| 4. Speech and languages | Product names and mixed-language terms come out exactly right, and agencies pay more for it. |
