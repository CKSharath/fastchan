# Mini Project 13 — Industry Trends → A FAST Channel with SCTE-35, SSAI and SGAI

**Topics:** linear playout, live HLS (media sequence, discontinuities,
program-date-time), SCTE-35 bit syntax and CRC, ad insertion architectures
(CSAI/SSAI/SGAI), EPG (XMLTV), media conformance, monitoring.
**Language:** Python + FFmpeg. **Duration:** 2 weeks, teams of 3.

## Part A — Trend scan (1 day)

Read streamingmedia.com for the last month (home page, *Short Cuts*, blogs,
features). Write a one-page summary of 5 trends with links, and propose one
mini project per trend (see [TRENDS.md](TRENDS.md) for the instructor's version).
Justify which one your team would build and why.

## Part B — Build the FAST channel (the rest)

Build `fastchan`: turn a library of college videos (lectures, fest highlights, club
promos) into a 24×7 FAST channel with ad breaks, SSAI and SGAI outputs and an EPG.
The reference implementation meets [INTERFACE.md](INTERFACE.md); yours must too.

### Milestones

| # | Deliverable | Evidence |
|---|-------------|----------|
| M1 | SCTE-35 encoder/decoder with CRC; decode 3 public samples | unit tests |
| M2 | `prepare`: conform + segment, break detection on real content | catalog + timing |
| M3 | Live house playlist passes `fastchan monitor` for 10 min, plays in VLC and Safari/hls.js | report |
| M4 | SSAI with targeting, frequency caps and beacons | beacon log analysis |
| M5 | SGAI with HLS Interstitials in hls.js | screen recording |
| M6 | XMLTV EPG validates (`xmllint --dtdvalid xmltv.dtd`) | output |
| M7 | Experiments + report | report |

### Experiments

1. **Splice quality.** Remove the conform step (serve assets with different resolution,
   frame rate, audio sample rate). Which players glitch at DISCONTINUITY (VLC, hls.js,
   Safari, a smart TV)? Document exactly what breaks.
2. **Break detection.** Hand-label natural break points in 3 real videos. Measure
   precision/recall of black∩silence detection; tune thresholds; try a shot-boundary
   detector (PySceneDetect) as a baseline.
3. **Beacon accuracy.** Play the SSAI stream in hls.js and stop playback mid-ad, seek,
   and reload. Compare server-side beacons with what was really watched. Why does the
   industry move towards client-side measurement with SGAI?
4. **Caching.** Put Nginx (proxy_cache) in front of the origin. Measure origin
   requests for 50 simulated viewers with `/channel`, `/ssai`, `/sgai`. Which outputs cache?
5. **Latency vs window.** Vary `segment_duration` (2, 4, 6) and `window_segments`.
   Measure live latency (PDT vs wall clock in the player) and startup time.

### Questions

1. Why must every asset have the same resolution, frame rate, codec profile, audio
   sample rate and channel layout? What does `EXT-X-DISCONTINUITY` reset in a player?
2. Derive `EXT-X-DISCONTINUITY-SEQUENCE` for a window starting at global segment g.
   Why does fastchan tag *every* break segment with a discontinuity?
3. Decode the SCTE35-OUT of one break by hand (bit by bit) and explain each field.
4. Compare `EXT-X-CUE-OUT` and `EXT-X-DATERANGE` signalling. Which is in the HLS RFC?
5. Why are SSAI playlists not cacheable, and how does SGAI fix this?

### Stretch goals (pick one)

- Continuous timestamps across splices (no DISCONTINUITY needed).
- VAST 4 ad responses + a VMAP schedule; integrate a public VAST test tag.
- DASH output with SCTE-35 `EventStream` alongside HLS.
- "Automation": generate the schedule automatically from metadata (genre, length,
  time-of-day rules) — the FAST automation trend.
- A second channel from the same library with a different schedule.

## Grading

| Criterion | Weight |
|-----------|--------|
| Part A trend summary and proposals | 10% |
| Channel works end-to-end; monitor passes for all outputs | 35% |
| Experiments and answers with evidence | 30% |
| Design/interface docs, reproducibility | 15% |
| Stretch goal | 10% |
