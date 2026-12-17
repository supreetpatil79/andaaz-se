# Andaaz Se: what did Dadi mean by "this much"?

## The problem

Winter in many Indian homes means gajar ka halwa, pinni, til ladoo: dishes made *andaaz se*,
by feel. When families record a grandmother cooking, the knowledge is in the video but not in
any form you can cook from. She says *"thoda sa ghee"* while holding up a spoon, or *"jab gajar
aisi ho jaaye, tab doodh daalna"* three seconds after the carrots looked right, with milk
already going in.

A transcript keeps the words and loses the meaning. A video summary keeps the gist and invents
the details. Neither tells a grandchild what "aisi" looked like.

## What it does

Upload a 90-second clip:
- Each step shows her words.
- **See the carrots** loops the moment she meant.
- **Hear Dadi** plays her voice.
- **Why this frame?** shows both times and the gap between them.

When the video cannot answer (the pan is blocked, two moments look equally likely, or her words
and the video disagree), the step says so. *Puchho Dadi Se* turns it into a question with the
frame attached. The family's answer updates the recipe, and the original evidence stays.

## The technical idea: speech and action are not simultaneous

The obvious approach, the frame at the same timestamp as the words, is wrong exactly when it
matters. Andaaz Se treats it as a temporal grounding problem:

- **The action is found independently.** For a condition-then-action phrase, the anchor (the
  milk pour) is located on its own. Only states before it are eligible, however close later
  frames are to her words.
- **Vision is blind to the transcript.** Each frame is described without the speech, so a misheard
  word cannot decide what a frame shows. Under kitchen noise, the speech model once heard गाजर
  (carrot) as राजमा (kidney beans). Because vision is independent, that becomes a visible
  contradiction and a question, not a wrong recipe.
- **Times come from the signal.** The speech model returns text only. Times come from detected
  voice regions, overlapping audio pieces that keep their source interval, and re-transcribing
  overlapping halves to narrow down where a reference word is.
- **Abstention is a feature.** A documented heuristic score is used, with hard exclusions and a
  margin test. When it is not sure, it asks.
- **No invented amounts.** Grams only come from a family-calibrated utensil times a cited density.

## Built on AWS

- **Amazon Bedrock, Voxtral Small:** Hindi and Hinglish speech to text, in Devanagari.
- **Amazon Bedrock, Nova Pro:** per-frame visual observations as strict JSON, in batches of 8.
- Bedrock runs in `us-east-1` because the account's plan does not allow Bedrock in `ap-south-1`.
- Amazon Transcribe was the first choice, but it is not available on this account's plan.

Every model call is cached by input hash, capped per job, and logged with its token usage and an
estimated cost.

## Results

See [EVALUATION.md](EVALUATION.md). It compares transcript only, the same-time frame, and our
grounding, on hand-labelled clips with a held-out take. Only measured counts are reported.

## What's next

- Browser recording on a phone.
- More dishes and vocabulary.
- A shareable family recipe book that keeps the clips.

## Tools and credits

- **AWS services:** Amazon Bedrock (Voxtral Small 24B, Nova Pro). Amazon Polly generated the
  synthetic test speech.
- **AI coding assistant:** Claude Code (Anthropic) was used throughout to write and test code
  and docs. Design decisions, footage, labels and review are by the team.
- **Open source:** listed with licenses in [THIRD_PARTY.md](../THIRD_PARTY.md).
