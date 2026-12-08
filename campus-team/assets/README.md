# Campus FAST programme library

Both campus channels use these three programmes, with the original picture
and audio kept intact. FFmpeg converted WebM to H.264/AAC MP4 and normalized
the pixel aspect ratio to square pixels while preserving the display aspect
ratio. The channel subsequently prepares MPEG-TS segments using its common
delivery profile. Each programme keeps the licence listed below, including
for its prepared video segments.

| File | Programme and credit | Licence |
|---|---|---|
| `lecture.mp4` | *Welcome (6.002x-1)* by Anant Agarwal for MITx. [Source](https://commons.wikimedia.org/wiki/File:Welcome_(6.002x-1).webm) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| `campus-news.mp4` | *Students talk about Wikipedia* by Gr3524a, featuring American University students. [Source](https://commons.wikimedia.org/wiki/File:Students_talk_about_Wikipedia.webm) | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |
| `club.mp4` | *Baxter full* by Muhannad Alomari, David C. Hogg, and Anthony G. Cohn, provided by University of Leeds Libraries. [Source](https://commons.wikimedia.org/wiki/File:Baxter_full.webm) · [Research dataset](https://doi.org/10.5518/110) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |

The [source and local probes](../../submission/evidence/final/source-profiles.json)
record acquisition URLs, format and stream information, and SHA-256 digests.
The [reference labels](../../submission/BREAK-LABELS.md) document how the
programme breaks were chosen.

To rebuild an MP4 from the corresponding original, use FFmpeg 9.1 with the
same settings and substitute the source and output filenames below.

```bash
ffmpeg -i original.webm -map 0:v:0 -map 0:a:0 -vf "scale=trunc(iw*sar/2)*2:ih,setsar=1,format=yuv420p" -c:v libx264 -preset fast -crf 20 -c:a aac -b:a 160k -movflags +faststart programme.mp4
```
