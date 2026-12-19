# Cue replay

Synthetic development fixtures only. These examples are used in tests and cannot measure accuracy on new videos.

Each cell scores the actual still shown to the cook. A long interval overlapping the label earns no credit by itself. Family choices and suggested images are excluded. This does not score transcription or vision independently.

| Clip / cue | Answerable | Speech time | 2.1 independent | 2.2 conditional |
|---|---|---|---|---|
| delayed_speech/aisi | yes | wrong · 24000 ms | abstained | hit · 20500 ms |
| gesture_before_words/thoda | yes | wrong · 12000 ms | hit · 10000 ms | hit · 10000 ms |
| misheard_ingredient/aisi | yes | wrong · 23000 ms | abstained | abstained |
| pan_hidden_until_pour/aisi | no | wrong · 24000 ms | abstained | abstained |
| speech_before_action/aisi | yes | wrong · 16000 ms | hit · 18000 ms | hit · 20500 ms |

Across 5 cues, 4 answerable. Wrong links include any link on a hidden cue.

- Speech time — 0 correct, 5 wrong, 0 abstentions.
- 2.1 independent — 2 correct, 0 wrong, 3 abstentions.
- 2.2 conditional — 3 correct, 0 wrong, 2 abstentions.
