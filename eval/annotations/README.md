# Annotations

One JSON file per clip, written by hand **before** looking at the system's output for that clip.
Clips themselves stay out of Git unless the cook has agreed to redistribution.

```json
{
  "clip": "gajar_take1.mp4",
  "media_sha256": "<sha256 of the exact uploaded file>",
  "split": "tuning",
  "labeller": "initials",
  "cues": [
    {
      "id": "aisi",
      "kind": "state_before_action",
      "speech_ms": [24000, 25600],
      "answerable": true,
      "valid_ms": [17500, 20900],
      "anchor_onset_ms": 21000,
      "note": "last clear view of the carrots before the milk"
    },
    {
      "id": "thoda-ghee",
      "kind": "amount",
      "speech_ms": [3100, 4400],
      "answerable": true,
      "valid_ms": [2500, 4200],
      "note": "spoon of ghee held over the pan"
    }
  ],
  "quantities": [
    { "ingredient": "ghee", "said": "थोड़ा सा", "weighed_g": 18 }
  ]
}
```

- `speech_ms`: start and end of the phrase, read from a waveform (e.g. Audacity), not from the app.
- `valid_ms`: every frame inside counts as correct. For "aisi … doodh daalna" it ends before the pour.
- `answerable: false` when the moment cannot be seen (pan blocked, out of frame). Any confident link
  there is counted as an error.
- `split`: `tuning` (used while setting thresholds) or `heldout` (scored once, after weights freeze).
- `sha256`: `shasum -a 256 clip.mp4`.

`kind` may also be `state`: a pointing word ("ye", "yah") at something visible with no action
anchor. It counts as a visual cue.

Held-out files carry `split: "heldout"` and an `independence` note saying how independent the
clip really is (a different segment of the same recording is not an independent clip).
