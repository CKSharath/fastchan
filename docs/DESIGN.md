# fastchan — Design

## 1. What a FAST channel is, technically

A FAST (free ad-supported streaming TV) channel is a *linear* channel assembled
from a *VOD* library: a playout system strings programmes together on a schedule,
inserts ad-break markers, and delivers one live HLS (or DASH) stream to platforms
(Samsung TV Plus, Pluto, Roku Channel, ...). The platform's ad server replaces the
breaks per viewer (SSAI) or, increasingly, signals them to the player (SGAI).
An XMLTV EPG tells the platform what is on.

## 2. Architecture

```mermaid
flowchart LR
  subgraph Prepare[fastchan prepare  (offline)]
    A[assets/*.mp4] --> BD[break detection<br/>blackdetect ∩ silencedetect]
    A --> CF[conform: scale/pad/fps/yuv420p<br/>x264 main, fixed GOP, AAC 48k stereo]
    BD --> CF
    CF --> SG[segment muxer: cuts at k·seg ∪ breaks]
    SG --> CAT[(catalog.json + media/*.ts)]
  end
  subgraph Origin[fastchan serve  (stateless per request)]
    CAT --> TL[timeline: loop of programmes + break slots]
    CLK[wall clock] --> TL
    TL --> H[house playlist<br/>SCTE-35 + CUE tags]
    TL --> S[SSAI playlist]
    TL --> G[SGAI playlist<br/>HLS Interstitials]
    ADS[ad decision server<br/>targeting · weights · caps] --> S
    ADS --> AL[/sgai/assets.json/]
    TL --> EPG[XMLTV]
  end
  S -- ad segment fetch --> BC[(beacons.jsonl)]
  H & S & G --> P[players / platforms]
  G -. late binding .-> AL
```

## 3. The timeline maths

One **loop** = the programmes in `schedule.order`; before every break segment, a
break slot of `break_duration / segment_duration` slate segments is inserted.
With N segments per loop and segment starts `s[i]` inside a loop of length L:

- global segment `g` → loop `g // N`, index `g % N`, start `epoch + (g//N)·L + s[g%N]`
- live edge at time `t`: the segment playing now is `i = bisect(s, (t−epoch) mod L)`;
  the window is the `window_segments` complete segments before it
- `EXT-X-MEDIA-SEQUENCE` = first g in the window
- `EXT-X-DISCONTINUITY-SEQUENCE` = loops·D + prefix[i] (D = discontinuities per loop)
- `EXT-X-PROGRAM-DATE-TIME` = absolute start of each segment
- break id (SCTE-35 `splice_event_id`) = loop·breaks_per_loop + break index

Everything is a pure function of the clock and the catalog, so restarts, several
origin servers behind a load balancer, and every SSAI session agree on numbering.

## 4. Key decisions

| Decision | Alternatives | Reason |
|----------|--------------|--------|
| Conform everything to one profile | Pass-through each asset | Different resolutions/codecs/audio layouts across a splice cause player resets and failures on TVs; one profile makes splices "seamless enough" with only DISCONTINUITY |
| Break points forced to segment boundaries (`-force_key_frames` + `-segment_times`) | Split segments at serve time | Ads can then replace whole segments; no re-encoding at request time |
| Every break segment carries `EXT-X-DISCONTINUITY` | Only at asset changes | An SSAI pod of 2–3 ads has extra internal discontinuities; tagging every break segment makes DISCONTINUITY-SEQUENCE identical for all sessions and the house feed (cost: a few redundant tags) |
| Ads conformed to multiples of the segment duration; pods fill breaks exactly (slate remainder) | Variable-length breaks | Segment count in a break is fixed → MEDIA-SEQUENCE identical for all sessions |
| SCTE-35 in both `DATERANGE SCTE35-OUT/IN` and `CUE-OUT/CONT/IN` | One dialect | Platforms differ; both are common in FAST delivery specs |
| Deterministic ad decisions per (session, break) | Random per request | Each playlist refresh must return the same ads for the same break |
| Server-side beacons when ad segments are fetched | Client beacons | That is how SSAI measures (and why it can over-count prefetches → dedup) |
| SGAI via HLS Interstitials with `X-ASSET-LIST` | `X-ASSET-URI` | Late binding: the decision happens when the player reaches the break |
| Black ∩ silence break detection | ML shot/scene models | Classic broadcast heuristic; explainable; ML is a stretch |
| Standard library HTTP server | Nginx + app server | Zero setup; fine for a class (and the monitor shows the cost) |

## 5. SSAI vs SGAI (what students should observe)

| Aspect | SSAI (`/ssai`) | SGAI (`/sgai`) |
|--------|----------------|----------------|
| Who stitches | Server rewrites the media playlist | Player switches to an interstitial asset |
| Playlist per viewer | Session-specific and served with `no-cache` | Session and targeting appear in the asset-list URL embedded in the playlist. A shared manifest requires moving that context to the asset-list request |
| Ad blockers | Hard to block (same origin, same playlist) | Easier (separate requests) |
| Measurement | Server-side beacons (fetch ≠ view) | Client-side (accurate, needs player support) |
| Player support | Every HLS player | hls.js ≥ 1.6, AVPlayer; many TVs not yet |
| Ad formats | Full-screen only | Can do squeeze-back / PiP, interactive |

## 6. Failure handling

| Failure | Behaviour |
|---------|-----------|
| No ad fits a break / no eligible ads | SSAI uses slate. SGAI returns an empty asset list when the entire pod is unfilled, and the player follows the resume offset |
| Break time not near a segment boundary | Ignored with a warning at `prepare` |
| Slate shorter than the longest break | `prepare` fails with a clear error |
| Unknown programme in schedule, bad durations | `channel.toml` validation error |
| Path traversal in `/media/…` | 403 |

## 7. Extension points

Continuous timestamps across splices (rewrite PTS at serve time or re-mux),
VAST 4 responses from the ADS, DASH output with SCTE-35 `EventStream`,
LL-HLS partial segments, ML ad-break detection (shot boundaries + scene
semantics), multi-channel scheduling from metadata ("automation"), CDN caching
experiments, SCTE 224 / ESNI blackout rules.
