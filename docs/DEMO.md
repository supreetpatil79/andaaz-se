# Demo script (165 s target, hard limit 180 s)

Record a pre-processed run of the real family clip. Every on-screen claim must match the app.
No live demo.

| Time | Screen | Voice-over |
|---|---|---|
| 0:00–0:15 | Real clip: Dadi stirring carrots, says *"jab gajar aisi ho jaaye, tab doodh daalna"* | "My grandmother's recipe has one instruction that matters: when the carrots look like *this*, add milk. Like what?" |
| 0:15–0:30 | Pause on the pour; a caption shows the gap between the carrots she meant and the words | "By the time she said it, the milk was already in. A transcript keeps the words and loses the moment." |
| 0:30–0:45 | Landing → Choose MP4 → disclosure expanded | "Andaaz Se. Upload a short family video. Audio pieces and frames go to Amazon Bedrock. The video stays here." |
| 0:45–1:00 | Processing milestones | "Voxtral reads her Hindi. Nova Pro looks at each frame without the transcript. Then our own engine links the two." |
| 1:00–1:30 | Cook along, the aisi step → **See the carrots** loop → **Hear Dadi** | "Here's what she meant: the last clear view of the carrots *before* the milk, not the frame at the same time as her words." |
| 1:30–1:50 | Why this step? side by side: "At her words" (milk already in) beside "What she meant" (carrots before the pour), then the gap and the reason | "Left: the frame at her words, with the milk already in. Right: what she meant, seven seconds earlier. Every step keeps that evidence." |
| 1:50–2:10 | Occluded take → "We can't see the carrots before the milk goes in" → Puchho Dadi Se question with the frame | "When the video can't answer, it doesn't guess. It asks the family." |
| 2:10–2:25 | Answer "2 chammach" → Ingredients shows family confirmed | "Her answer goes into the recipe, and the original stays." |
| 2:25–2:45 | Evaluation table (real numbers from eval/report.md) | "On our labelled clips: same-time frames versus ours, including the held-out take." |
| 2:45–2:55 | Title card | "Andaaz Se. Keep the recipe, and the way she made it." |

Checklist:
- The real clip has written permission for public use.
- The numbers on screen are copied from `eval/report.md`.
- The cached run is labelled as such if shown.
- No account ids, keys or local paths are on screen.
- Captions are in English, with Devanagari for her words.
- The video is under 3:00; check the YouTube length after upload.
