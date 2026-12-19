# Demo script (2:50 target, hard limit 3:00)

The video has to show what Andaaz Se does, who it is for and where AWS fits. There is no live demo.

## Before recording

1. Get the cook's written permission to show the clip publicly.
2. Upload the family clip to the live site and let it finish (about 3 minutes). Note the job id and
   set it as `ANDAAZ_SAMPLE_JOB` in `/opt/andaaz/env`, so judges can open it as the example.
3. Use a clean browser window: no bookmarks bar, no AWS console, no account ids or local paths.
4. Have [`architecture.png`](architecture.png) ready as a full-screen slide.

## Script

| Time | On screen | Voice-over |
|---|---|---|
| 0:00–0:20 | The family clip: Dadi at the stove saying *"jab gajar aisi ho jaaye, tab doodh daalna"* | "Every winter, Dadi makes gajar halwa. Her recipe has one instruction that matters: when the carrots look like *this*, add the milk. Like *what*?" |
| 0:20–0:35 | Freeze on the pour, with a caption showing the gap between her words and the moment she meant | "A transcript keeps her words and loses the moment. When grandparents go, that is how family recipes disappear." |
| 0:35–0:50 | The live site with the URL visible. Drop in the video. | "Andaaz Se. Anyone in the family uploads a short cooking video from their phone." |
| 0:50–1:10 | Processing milestones, sped up and labelled "2× speed" | "On Amazon Bedrock, Voxtral hears her Hindi and Nova Pro watches the pan without seeing the words. Our engine connects the two." |
| 1:10–1:40 | **Cook along** → **Why this moment?** → **Hear Dadi** | "Here is what she meant: the carrots just before the milk, with her own voice replayed." |
| 1:40–2:05 | **Puchho Dadi Se**: answer the "thoda sa" question with the real amount | "When it isn't sure, it doesn't guess. It asks the family, because a wrong amount ruins a recipe." |
| 2:05–2:30 | [`architecture.png`](architecture.png) | "Everything runs on AWS: three Bedrock models, a private S3 bucket that deletes videos after two days, EC2 behind HTTPS, an IAM role instead of keys, and one CloudFormation stack." |
| 2:30–2:50 | **Recipe card** → print view | "What the family keeps is a recipe card with her words, her moments and her amounts. Something to share when everyone is home this season." |
| 2:50–3:00 | Name and live URL | "Andaaz Se. Keep the recipe, and the way she made it." |

Use the narration only where it matches the real result:

- If the cue was linked automatically, show that first. Use a genuinely ambiguous step for the family choice.
- Quote the measured gap between words and moment. Never script a fixed offset.

## Checklist

- [ ] Written permission from the cook for public use.
- [ ] Sped-up or cached footage is labelled.
- [ ] No accuracy claims. Show the behaviour instead: it asks rather than guessing.
- [ ] No account ids, keys, signed URLs or local paths on screen.
- [ ] English captions, with Devanagari for the cook's words.
- [ ] Under 3:00 after uploading to YouTube. Check the length there.
