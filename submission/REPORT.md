# Campus FAST Channel engineering report

## Build and verification

Campus FAST and Campus FAST After Class share three openly licensed university
videos. The main schedule opens with the MITx circuits lecture, followed by
American University student interviews and a University of Leeds robotics
demonstration. The second schedule opens with the robotics demonstration.
Both channels have independent work directories and XMLTV identifiers.
[Credits and licences](../campus-team/assets/README.md) · [Coexistence check](evidence/final-2/coexistence.json)

The main channel's preparation run took 10.9 seconds and produced 93
timeline segments and three 12-second breaks in a 351.04-second loop.
Representative segments from each asset, including promos and slate, have
640×360 H.264 Main video at 25 fps and AAC-LC stereo audio at 48 kHz.
[Source and local probes](evidence/final/source-profiles.json) · [Profile checks](evidence/final/profiles.json) · [Catalogue](evidence/final/catalog.json)

Both channels passed all three 600-second monitors with zero errors.

| Channel | Feed | Segments | Cue-outs / cue-ins | SSAI ad segments | SGAI interstitials |
|---|---|---:|---:|---:|---:|
| Campus FAST | House | 164 | 5 / 5 | 0 | 0 |
| Campus FAST | SSAI | 164 | 5 / 5 | 12 | 0 |
| Campus FAST | SGAI | 164 | 5 / 5 | 0 | 5 |
| After Class | House | 165 | 6 / 5 | 0 | 0 |
| After Class | SSAI | 165 | 6 / 5 | 12 | 0 |
| After Class | SGAI | 165 | 6 / 5 | 0 | 6 |

The stream-copy SSAI recordings measured 30.064 seconds on the main channel and 30.067 seconds on After Class.
[Monitor summaries](README.md#evidence-index) · [Main SSAI recording](evidence/final/ssai-recording.ts) · [After Class recording](evidence/final-2/ssai-recording.ts)

At a fixed time, the three main-channel feeds matched at media sequence 201,
discontinuity sequence 31, and six segments. The house manifest was identical
after an origin restart at the same clock time. The SSAI session cache starts
fresh on restart. Both three-hour XMLTV guides validated against the original
DTD, and 93 listings per channel matched the expected timeline.
[Fixed-clock evidence](evidence/final/fixed-clock.json) · [Main guide validation](evidence/final/epg-dtd-validation.txt) · [Second guide validation](evidence/final-2/epg-dtd-validation.txt)

Chrome fetched the filled SGAI asset list and played the ad assets before
resuming the MITx lecture. An empty asset list caused Chrome to show the
slate and then resume the lecture. The no-fill trace contains a recoverable
buffer stall and seek-over-hole event.
[Filled recording](evidence/final/browser/sgai-filled.webm) · [Empty asset-list recording](evidence/final/browser/sgai-no-fill.webm) · [Playback events](evidence/final/browser/)

## Changes to the starter

- Ad and slate slot durations come from conformed video. A complete four-second
  segment could previously have a 4.08-second CSV entry because the initial
  encoder delay was included. Both SCTE-35 cues now use the same timeline
  boundaries. Active date ranges survive the sliding window, and the monitor
  counts distinct interstitial IDs.
- The ad server checks the cap, chooses the pod, and records the selections
  inside one lock. Refreshes reuse the same decision. SSAI records delivery
  beacons after a successful segment GET. HEAD requests and failed responses
  produce zero beacons. A successful prefetch can still arrive ahead of playback.
- The status API reports break state for the segment currently airing. The
  monitor reports missing and malformed live segment timing in its JSON
  result. XMLTV escapes quotes and ampersands in channel attributes.
- The self-test tracks its own processes and cleans up its temporary directory.
  The player pins hls.js 1.7.4. The recorder stream-copies audio and video while
  correcting timestamp jumps larger than 0.5 seconds. The original 10-second
  FFmpeg threshold left a reproducible short capture in the demo.
  [FFmpeg timestamp option](https://ffmpeg.org/ffmpeg.html) · [Demo recording trials](evidence/demo/record-splice-qa.json)
- The CLI, HTTP routes, response shapes, and standard-library Python runtime
  stay compatible with the supplied interface. The tests include three
  published SCTE-35 sections and a generated CRC round trip. All 19 tests
  passed, including regressions for beacons, break status, live timing,
  and XMLTV escaping. The suite also passed on Python 3.11. All six local
  Postman assertions passed on the final channel.
  [Interface](../docs/INTERFACE.md) · [Test output](evidence/final/tests.txt) · [Postman smoke check](evidence/postman/run.txt)

## Experiments on the final library

### 1. Splice quality

Both runs use the same break and timeline. The control uses 640×360, 25 fps
and 48 kHz throughout. The variant changes the MITx programme to 480×270,
30 fps and 44.1 kHz while preserving the segment boundaries and keeping the
slate uniform. Chrome reported programme → slate → programme with no HLS
error in either run. VLC activated audio and video decoders and fetched
post-break programme segments in both runs. It reported 21 transport
discontinuity lines on the control and 33 on the mixed profile. The VLC
control returned code 1 after the monitored playback. These headless tests
exercised the splice and collected player events. A separate 45-second
LibVLC run sampled playback counters twice a second and stopped cleanly
for both profiles. Both runs decoded audio and video and reported zero
lost audio buffers and pictures. Audible dropouts and visual A/V sync
were outside the measurements. Safari and a smart TV were unavailable.
[Chrome control](evidence/final/splice/conformed.json) · [Chrome mixed profile](evidence/final/splice/mixed-profile.json) · [VLC control](evidence/final/splice/vlc-conformed.json) · [VLC mixed profile](evidence/final/splice/vlc-mixed-profile.json)
[LibVLC control counters](evidence/final/splice/vlc-counters-conformed.json) · [LibVLC mixed-profile counters](evidence/final/splice/vlc-counters-mixed-profile.json)

### 2. Break detection

Independent visual labels identify two chapter handoffs in the MITx
lecture and four interview transitions in the American University clip.
The Baxter montage has no labelled chapter breaks. It has a separately
selected editorial slot between tabletop trials. The evaluation matched
each detection to at most one label within ±1 second.

| Detector | True positives | False positives | False negatives | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| Default black + silence | 0 | 0 | 6 | — | 0% |
| Tuned black + silence | 0 | 0 | 6 | — | 0% |
| PySceneDetect, threshold 27 | 2 | 40 | 4 | 4.8% | 33.3% |

The tuned settings were a 0.25 s minimum gap, a 0.15 pixel threshold,
and −40 dB for silence. Precision is undefined when a detector predicts
zero breaks. PySceneDetect matched both chapter handoffs in the lecture,
but its extra detections mostly correspond to shot changes within
chapters. Neither method found the four student-interview crossfades.
[Hand labels and criteria](BREAK-LABELS.md) · [Raw detections and scores](evidence/final/break-detection/break-detection.json)

### 3. Beacon accuracy

| Player action | Sessions | Ad fragments reached in trace | Impressions | 25% | 50% | 75% | Completes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Full play | 1 | 3 | 2 | 0 | 1 | 0 | 2 |
| Stop in ad | 1 | 1 | 2 | 0 | 1 | 0 | 2 |
| Seek back | 1 | 1 | 2 | 0 | 1 | 0 | 2 |
| Reload | 2 | 1 before reload | 4 | 0 | 1 | 0 | 3 |

The player paused 1.508 seconds into its first ad and reached one ad
fragment. The origin logged two completions by the end of that run. The seek
stayed in one session and also produced two completions while the trace reached
one ad fragment. Prefetch and the limited number of ad segments explain why
fetch-based quartile events can overstate viewing or skip intermediate markers.
[Full play](evidence/final/browser/beacon-play.json) · [Stop](evidence/final/browser/beacon-stop.json) · [Seek](evidence/final/browser/beacon-seek.json) · [Reload](evidence/final/browser/beacon-reload.json)

### 4. Caching

Nginx started with a clean cache for each feed. Fifty viewers polled every
two seconds for 24 seconds, using distinct sessions and fetching each new
segment. The cache key included the full request URI and the proxy honoured
the origin headers.

| Feed | Live playlist origin requests | Shared segment origin requests / total | Shared media hit rate |
|---|---:|---:|---:|
| House | 600 | 13 / 650 | 98.0% |
| SSAI | 600 | 10 / 500 | 98.0% |
| SGAI | 600 | 19 / 800 | 97.6% |

All 150 session-specific SSAI ad-segment requests, 50 SGAI asset-list
requests, and 92 SGAI ad-playlist requests reached the origin. The shipped
SGAI manifest embeds a viewer-specific asset-list URL during a break.
[Raw Nginx measurements](evidence/final/cache/)

### 5. Latency and window size

The experiment rebuilt the catalogue for 2-, 4-, and 6-second segments,
kept a 12-second break, and ran three fresh Chrome sessions per
configuration. Startup is the time from the first playlist request to
the first `playing` event. Live latency is the wall-clock distance from
the video's programme time on its first presented frame. These are
localhost measurements with a three-segment live-sync target.

| Segment × window | Startup median and range (ms) | Latency median and range (s) |
|---|---:|---:|
| 2 s × 4 | 428 (362–658) | 6.84 (6.58–7.72) |
| 2 s × 6 | 302 (288–310) | 7.19 (6.44–7.85) |
| 4 s × 4 | 270 (246–273) | 13.00 (12.39–13.57) |
| 4 s × 6 | 243 (242–246) | 15.05 (14.52–15.60) |
| 6 s × 4 | 265 (249–267) | 20.53 (19.98–21.08) |
| 6 s × 6 | 256 (235–256) | 22.67 (22.09–23.23) |

Shorter segments reduced measured live latency at both window lengths.
The 2-second, four-segment setting had the highest median startup time
and widest startup spread in this sample.
[All 18 trials](evidence/final/latency/latency-trials.csv)

**Tool versions.** Python 3.13.2 for the channel and Python 3.12.11 for the
browser experiments, FFmpeg and FFprobe 9.1 with libx264, Chrome
158.0.8127.108, hls.js 1.7.4, Playwright 1.65.3, VLC 3.0.23, Nginx 1.30.8,
PySceneDetect 0.7.4, libxml2 2.9.14, and Postman CLI 1.80.0.
[Launch commands and evidence index](README.md)
