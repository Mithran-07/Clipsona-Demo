# Private scenario manifest template

Copy this structure into `manifest.json` in the private scenario directory. The example deliberately fails validation until permission and real assets are supplied. Make one entry per actual file, with 1–2 references, 5–8 originals and optional music. Compute the SHA-256 of the file placed in the scenario with `shasum -a 256 <file>`. Use an internal permission reference with no personal details in the filename. Keep the referenced permissions and any owner identity separately in the private scenario record.

```json
{
  "schema_version": 1,
  "dataset_id": "product-showcase-01",
  "category": "product",
  "media_kind": "real",
  "assets": [
    {
      "role": "reference",
      "path": "references/ref-slow.mp4",
      "sha256": "<64 lowercase hex digits>",
      "permission": {
        "basis": "explicit_permission",
        "evidence_ref": "<private authorization reference>",
        "confirmed_for_local_edit_and_review": false
      },
      "lighting": "<describe actual light>",
      "camera_motion": "<describe actual camera motion>",
      "editing_characteristics": "<describe shot types, audio, and known editorial characteristics>"
    }
  ],
  "creative_brief": "Open with the product in use. Show one detail and finish on the result.",
  "target_frames": 450,
  "reference_preference": "single",
  "reference_path": "references/ref-slow.mp4",
  "pace": "reference",
  "source_audio": "retain",
  "source_gain_milli": 1000,
  "music": {"include": false, "gain_milli": 300, "offset_frames": 0, "align_pulses": false},
  "opening_caption": "",
  "expected_characteristics": ["The main subject remains visible in the 9:16 crop."]
}
```

Change the permission flag to true only after reviewing authorization to copy, edit, and show the media to the local reviewers. For music verify that synchronization with video is covered. Record any conditions, expiry and required attribution privately. For a licensed item use `license`. For your own footage use `self_recorded` after checking the other material and people in the recording. The synthetic benchmark uses `synthetic` in a separate dataset.

Valid categories are `product`, `travel-lifestyle`, `talking-head`, `food-local-business` and `event-highlight`. Put reference, original and music assets in `references/`, `originals/` and `music/` respectively. Blend requires two references and a null `reference_path`. Use `include: true` only with an authorized music record. Keep this manifest, permissions, exports and reviewer responses outside Git.
