# Demo script (165 s target, hard limit 180 s)

Capture one permissioned upload from a real family cooking video. Keep the same job
on screen throughout. Label accelerated footage and cached results. Show **Processing
details** and zoom in far enough to read the models and request counts. A separate
access check does not establish that AWS processed the recipe shown.

| Time | Screen | Voice-over |
|---|---|---|
| 0:00–0:15 | Real clip: Dadi stirring carrots, says *"jab gajar aisi ho jaaye, tab doodh daalna"* | "My grandmother's recipe has one instruction that matters: when the carrots look like *this*, add milk. Like what?" |
| 0:15–0:30 | Pause on the pour; a caption shows the gap between the carrots she meant and the words | "By the time she said it, the milk was already in. A transcript keeps the words and loses the moment." |
| 0:30–0:45 | Landing → Choose MP4 → disclosure expanded | "Andaaz Se. Upload a short family video. Audio pieces and frames go to Amazon Bedrock. The video stays here." |
| 0:45–1:00 | Processing milestones | "On Amazon Bedrock, Voxtral transcribes Hindi, Nova Pro reads frames independently, and Nova Lite matches ingredient names. Our local code connects the moments." |
| 1:00–1:25 | Cook along → Why this moment? → Hear Dadi → tap the cooking cue and switch to the pour | “Her words and the right moment can be seconds apart. You can see the pan just before the addition and the first frame where it happens.” |
| 1:25–1:45 | On an ambiguous step, use Find another frame, then Use this moment. Open Why this step? | “The family can choose the frame and compare it with the one at her words.” |
| 1:45–2:00 | Change choice → None of these on an unsuitable example. Return to her audio. | “If none fits, the audio stays available and the step stays open.” |
| 2:00–2:15 | Play the “thoda sa” line, show the gesture and save the cook’s real answer in Puchho Dadi Se | “We keep the cook’s own measurement alongside the original words.” |
| 2:15–2:35 | Open Processing details on a real job. Show which calls ran on Bedrock and which were cached. Then show the updated ingredient amount | “These are the calls recorded for this recipe. Now a first-time cook has both the way the pan should look and the amount the family confirmed.” |
| 2:35–2:45 | Open Recipe card and show its print view with the cook’s words and photo | “Andaaz Se. Keep the recipe and the way she made it.” |

Use the sample narration only where it matches the real recording. If the cue was automatically
linked, show that result first and use another genuinely ambiguous step for the family choice.
Use the measured time difference. Do not script a fixed offset.

Checklist:
- The real clip has written permission for public use.
- Any accuracy figures identify the engine version, footage and metric. Skip claims you cannot demonstrate.
- The cached run is labelled as such if shown.
- No account ids, keys or local paths are on screen.
- Captions are in English, with Devanagari for her words.
- The video is under 3:00; check the YouTube length after upload.
