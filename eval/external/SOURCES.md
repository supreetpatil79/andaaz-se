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
