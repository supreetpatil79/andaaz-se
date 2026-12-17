# External development footage

Used only to develop and test the pipeline on real kitchen audio and video. Not family footage,
not used in the demo as if it were. The media files are not committed (see .gitignore).

| File | Source | Author | Licence | Retrieved | Checks |
|---|---|---|---|---|---|
| `download/babycorn.webm` (406 s, 202,709,329 bytes) | [Wikimedia Commons: Restaurant Style Crispy Baby Corn Manchurian Recipe](https://commons.wikimedia.org/wiki/File:Restaurant_Style_Crispy_Baby_Corn_Manchurian_Recipe_-_Indo_Chinese_Starter_-_Crispy_Chilli_Baby_Corn.webm) | Kitchen ke kisse by Diksha (YouTube, imported to Commons) | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | 2026-12-17 | SHA-1 `86800ad1…2065fcb` matches Commons |
| `babycorn_090_180.mp4` | Excerpt 90–180 s of the above, scaled to 720 px wide, H.264/AAC | same | CC BY 3.0 (adapted: trimmed and re-encoded) | 2026-12-17 | `shasum -a 256` recorded in `eval/annotations/babycorn_090_180.json` |

Reproduce:

```bash
curl -L -o eval/external/download/babycorn.webm "https://upload.wikimedia.org/wikipedia/commons/b/bd/Restaurant_Style_Crispy_Baby_Corn_Manchurian_Recipe_-_Indo_Chinese_Starter_-_Crispy_Chilli_Baby_Corn.webm"
ffmpeg -ss 90 -i eval/external/download/babycorn.webm -t 90 -vf scale=720:-2 -c:v libx264 -preset veryfast -crf 23 -pix_fmt yuv420p -c:a aac -b:a 128k -ac 1 eval/external/babycorn_090_180.mp4
```

## Held-out segment: babycorn_240_330.mp4

Same source file. Excerpt 240–330 s, cut after the engine was frozen (tag `engine-frozen-0.4.0`):

    ffmpeg -ss 240 -t 90 -i babycorn.webm -vf scale=-2:720 -c:v libx264 -preset veryfast -crf 26 -c:a aac -b:a 96k babycorn_240_330.mp4

SHA-256 of the excerpt as produced here: `44b7c66ddeb3672ba678d50c6e7465920cfd45e04e3bf9c881fde75cc6ee783d`
(re-encoding with another FFmpeg build may differ).

Licence caveat: on 2026-12-17 the Commons file was in "License review needed (video)", so the
CC BY 3.0 claim had not yet been confirmed by a Commons reviewer. Neither excerpt is redistributed.

No independent, openly licensed Hindi home-cooking video was found on Wikimedia Commons
(searched recipe terms, Category:Videos of cooking recipes, and the uploader's 9,000 files).

## Second held-out set: babycorn_000_090.mp4 and babycorn_330_406.mp4

Same source file, cut after the engine was frozen at `engine-frozen-0.5.4`:

    ffmpeg -ss 0 -t 90 -i babycorn.webm -vf scale=-2:720 -c:v libx264 -preset veryfast -crf 26 -c:a aac -b:a 96k babycorn_000_090.mp4
    ffmpeg -ss 330 -t 76 -i babycorn.webm -vf scale=-2:720 -c:v libx264 -preset veryfast -crf 26 -c:a aac -b:a 96k babycorn_330_406.mp4

These are the last unused parts of this recording. The 240–330 s segment was held out once and
then used for development; it is now a tuning segment.
