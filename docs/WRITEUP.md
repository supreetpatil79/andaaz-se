# Andaaz Se

## A first winter away from home

A student wants to make Dadi’s gajar ka halwa for friends. In the family video,
she says “जब गाजर ऐसी हो जाए तब दूध डालना” — add milk when the carrots look like
this. By the time she says it, the milk may already cover the carrots. Which
texture did she mean?

## From a short clip to a recipe

Upload up to 90 seconds of Hindi or Hinglish cooking footage. Hear Dadi plays
the original line. The cook can compare the pan at the time of her words with
the selected frame before the pour, then replay the action. A “thoda sa” gesture
can prompt a question about the amount. The family can pick a better frame or
give a measure in their own words. The printable card preserves the original
quote, selected images and unresolved amounts.

## Where AWS fits

FastAPI and FFmpeg run locally. Amazon Bedrock receives short audio segments,
resized frames and text. Mistral Voxtral Small transcribes the Hindi. Amazon
Nova Pro examines the frames independently of the transcript. Amazon Nova Lite
translates the lines and maps ingredient names across both sets of observations.

Our local matcher finds the ingredient entering the pan, then works backward
to the last clear view of the food. A cut, a blocked view or two plausible
pours can send the step to the family. If a transcript reading suggests a
warning like “दूध मत डालना”, the app asks for clarification. Processing details
show the model calls and cache hits recorded for that job.

## What we measured

On one earlier development video, the independent matcher selected three
correct moments and one wrong one across 11 cues. The timestamp baseline
found six correct. An extra model pass made two wrong selections in three
promotions. That led us to keep family review for uncertain matches.

In five constructed cases, the current matcher found three correct frames and
left two unresolved. These examples test specific behaviours. Accuracy on
independent family recordings remains unmeasured.

[Earlier comparison](ENGINE_V2.md) · [Controlled replay](../eval/replay-fixtures.md)

## Credits

Claude Code and OpenAI Codex assisted with implementation, testing and
documentation. An OpenAI chat assistant helped with planning. Amazon Polly generated synthetic
test speech. See [third-party acknowledgements](../THIRD_PARTY.md).
