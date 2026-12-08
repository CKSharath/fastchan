# fastchan — Interface Specification

## 1. Command line

`fastchan [-c channel.toml] [-v] <command>`

| Command | Purpose | Options | Output |
|---------|---------|---------|--------|
| `init DIR` | Create channel folder + `channel.toml` | `--demo`, `--program-seconds 60`, `--force` | JSON |
| `prepare` | Break detection, conform, segment, write `.fastchan/catalog.json` | – | JSON `{catalog, seconds, loop_duration_s, segments_per_loop, breaks_per_loop, target_duration}` |
| `epg` | Programme guide from now | `--hours 3`, `--xml` | text / XMLTV |
| `serve` | HTTP origin | `--host 0.0.0.0`, `--port 8090`, `--duration S` | – |
| `monitor URL` | Validate a live media playlist | `--seconds 60`, `--no-fetch` | JSON report; exit 3 if not ok |
| `record URL OUT` | Record live HLS with FFmpeg (`-c copy`) | `--seconds 60` | JSON `{output, duration}` |
| `scte35 decode VALUE` | Decode hex (`0xFC…`) or base64 | – | JSON |
| `scte35 out\|in` | Encode `splice_insert` | `--event-id`, `--pts S`, `--duration S` | JSON `{hex, base64}` |
| `doctor` | Check ffmpeg/ffprobe | – | text |

Exit codes: 0 ok · 1 error · 2 usage · 3 monitor found problems.

## 2. channel.toml

| Key | Default | Notes |
|-----|---------|-------|
| `channel.name`, `channel.id`, `channel.language` | | EPG |
| `channel.segment_duration` | 4 | 1–10 s; all break/ad durations are multiples |
| `channel.window_segments` | 6 | Live window length |
| `channel.epoch` | `2026-01-01T00:00:00Z` | Timeline origin |
| `channel.work_dir` | `.fastchan` | Catalog + media |
| `profile.width/height/fps/video_bitrate/audio_bitrate/preset` | 640/360/25/800k/96k/veryfast | Conform target |
| `slate.file` | `assets/slate.mp4` | Must be ≥ longest break |
| `ads.default_break_duration` | 16 | s |
| `ads.frequency_cap_per_hour` | 2 | Per session and ad; 0 = no cap |
| `[[program]] id, title, file` | required | |
| `[[program]] description, genre` | | EPG |
| `[[program]] breaks` | `[]` | `"auto"` or list of seconds |
| `[[program]] break_duration` | `ads.default_break_duration` | s |
| `[[ad]] id, file, advertiser` | | Ad is padded/trimmed to a multiple of the segment duration |
| `[[ad]] targeting` | `{geo=[], device=[]}` | Empty list = any |
| `[[ad]] weight` | 1 | Selection weight |
| `schedule.order` | required | Programme ids, looped |

## 3. HTTP API (`fastchan serve`)

| Method/Path | Query | Response |
|-------------|-------|----------|
| `GET /` | | Player (hls.js): House / SSAI / SGAI |
| `GET /channel/live.m3u8` | | House live media playlist |
| `GET /ssai/live.m3u8` | `session`, `geo`, `device` | Without `session`: **302** to a new session URL. With: SSAI playlist |
| `GET /sgai/live.m3u8` | `session`, `geo`, `device` | House playlist + interstitial DATERANGEs |
| `GET /sgai/assets.json` | `b` break id, `d` duration, `s`, `geo`, `device` | `{"ASSETS":[{"URI":"/vod/ad/<id>.m3u8?...","DURATION":8.0}]}` |
| `GET /vod/ad/<id>.m3u8` | | VOD playlist of one ad |
| `GET /ssai/ad/<id>/<file>.ts` | `s`, `b`, `i` (segment index), `n` (count) | Ad segment; successful GET responses record `impression`/quartile/`complete` delivery beacons |
| `GET /media/<asset>/<file>.ts` | | Segment (`video/mp2t`, cacheable) |
| `GET /ads/decision` | `session`, `break`, `duration`, `geo`, `device` | `{"session","break","pod":[ids],"durations":[s]}` |
| `GET /ads/beacons` | | Last 200 beacon records |
| `GET /epg.xml` | `hours` (24) | XMLTV from one hour ago |
| `GET /status` | | Channel, now, programme, `in_break` at the current wall-clock time, latest published segment sequence, sessions, beacons, next items |

All responses send `Access-Control-Allow-Origin: *`; playlists `Cache-Control: no-cache`.
Delivery beacons can reflect a player prefetch. HEAD requests and failed media
responses produce zero delivery beacons.

## 4. Playlist profiles

Common header: `EXT-X-VERSION:6` (7 for SGAI), `TARGETDURATION` = max rounded EXTINF,
`MEDIA-SEQUENCE`, `DISCONTINUITY-SEQUENCE`, `INDEPENDENT-SEGMENTS`. Every segment has
`EXT-X-PROGRAM-DATE-TIME`. `EXT-X-DISCONTINUITY` precedes: the first segment of each
programme, every break segment, and the first segment after a break.

An active break's date ranges stay in the playlist as its start slides out of
the window. Repeated date ranges keep the original ID and start date. Closing
SCTE-35 tags carry the elapsed duration from the original start to the first
programme segment after the break. CUE tags continue to describe the position
of each segment relative to the break.

Break signalling (house and SSAI):

```
#EXT-X-DATERANGE:ID="break-<id>",START-DATE="…",PLANNED-DURATION=16.000,SCTE35-OUT=0xFC30…   (first break segment)
#EXT-X-CUE-OUT:DURATION=16.000
#EXT-X-CUE-OUT-CONT:ElapsedTime=4.080,Duration=16.000                                        (following break segments)
#EXT-X-DATERANGE:ID="break-<id>",START-DATE="…",END-DATE="…",DURATION=16.000,SCTE35-IN=0xFC30…  (first segment after)
#EXT-X-CUE-IN
```

SCTE-35 payloads: `splice_insert`, `splice_event_id` = break id, `out_of_network` 1/0,
`splice_time` = segment start in 90 kHz (mod 2³³), `break_duration` with `auto_return=1`
on cue-out, CRC-32/MPEG-2.

SGAI adds, before the first break segment:

```
#EXT-X-DATERANGE:ID="ad-<id>",CLASS="com.apple.hls.interstitial",START-DATE="…",DURATION=16.000,
  X-ASSET-LIST="/sgai/assets.json?b=<id>&d=16&s=<session>&geo=..&device=..",X-RESUME-OFFSET=16.000,X-RESTRICT="SKIP,JUMP",CUE="ONCE"
```

## 5. Files

| File | Content |
|------|---------|
| `.fastchan/catalog.json` | `{segment_duration, programs:{id:{title, segments:[{uri,start,duration}], break_before_segment:[i], break_duration, duration}}, ads:{id:{advertiser,duration,segments}}, slate:{segments,duration}}` |
| `.fastchan/media/<asset>/NNNNN.ts` | Conformed MPEG-TS segments (+ `segments.csv`) |
| `.fastchan/beacons.jsonl` | `{"time","session","break","ad","event"}` per line |

## 6. monitor report

`{url, polls, segments, discontinuities, cue_out, cue_in, interstitials, ad_segments,
segment_fetch_ms_max, bytes, errors[], error_count, ok}`. Checks: `#EXTM3U`, EXTINF ≤
TARGETDURATION, MEDIA-SEQUENCE never decreases, URIs stable per sequence number,
DISCONTINUITY-SEQUENCE accounting when segments leave the window, PDT continuity
(±50 ms), stalls (> 3 × target without advancing), segments are MPEG-TS (sync byte 0x47).
The interstitial count is the number of distinct IDs seen during the run.
The live profile requires a positive EXTINF and valid PROGRAM-DATE-TIME on
every segment. Missing or malformed timing produces an error in the JSON
report and exit code 3.
