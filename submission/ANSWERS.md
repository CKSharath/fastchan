# Assignment answers

## 1. Media conformance and discontinuities

Matching H.264 profile and dimensions avoids a decoder or output surface
reconfiguration at the splice. Matching frame rate keeps the cadence and
timestamp increments predictable. Matching AAC sample rate and channel layout
keeps the audio decoder and renderer configured the same way. An
`EXT-X-DISCONTINUITY` marks a boundary where timestamps or stream properties
can change. It lets the player establish new timing and demux or decoder
state as needed. The tag cannot make two different encodes identical. The
[FFprobe profiles](evidence/final/profiles.json) show the control settings.
[RFC 8216 §4.3.2.3](https://www.rfc-editor.org/rfc/rfc8216#section-4.3.2.3)

## 2. Discontinuity sequence

Let `N` be the segments per loop, `D` the number of discontinuity tags per
loop, and `prefix[i]` the count of tagged segments strictly before index
`i` in a loop. For the first global segment `g` in the window, write
`g = qN + i`, where `0 ≤ i < N`. The header is
`EXT-X-DISCONTINUITY-SEQUENCE = qD + prefix[i]`. The tag on segment `g`
belongs in the playlist and is excluded from the header count.

An SSAI session can switch ad assets at a different slot from another
session. Putting a discontinuity before every slot gives all renditions the
same count, even when they insert different ads or slate. The
[fixed-clock capture](evidence/final/fixed-clock.json) shows media sequence
201 and discontinuity sequence 31 for all three outputs.

## 3. Decode a cue from the final channel

The [captured manifest](evidence/final/snapshot-house.m3u8) produced the following
SCTE35-OUT. Offsets count from zero, most significant bit first.

```text
FC 30 25 00 00 00 00 00 00 00 FF F0 14 05 00 00 00 06 7F EF
FF CD 0C 5C A0 FE 00 10 7A C0 00 01 00 00 00 00 F7 63 23 1D
```

| Bits | Read from the section | Meaning |
|---|---|---|
| 0–7 | `11111100` | `table_id` = `0xFC`, a splice information section. |
| 8–23 | `0·0·11·000000100101` | Syntax and private flags are zero, SAP type is 3, and section length is 37 bytes after the three-byte header. |
| 24–31 | `00000000` | Protocol version 0. |
| 32–71 | `0` + six zero bits + 33 zero bits | Unencrypted, encryption algorithm 0, PTS adjustment 0. |
| 72–79 | `0x00` | Control-word index 0. |
| 80–111 | `0xFFF · 0x014 · 0x05` | Tier `0xFFF`, command length 20 bytes, `splice_insert`. |
| 112–151 | `0x00000006 · 0·1111111` | Event ID 6, cancel flag clear, then seven reserved bits. |
| 152–159 | `1·1·1·0·1·111` | Out of network, program splice, duration present, timed splice, compliance flag set, then reserved bits. |
| 160–199 | `1·111111·0x1CD0C5CA0` | Time specified. The 33-bit PTS is 7,735,106,720 ticks, or 85,945.630222 s on the 90 kHz clock, which wraps at `2^33` ticks. |
| 200–239 | `1·111111·0x000107AC0` | Auto-return enabled. The 33-bit duration is 1,080,000 ticks, or 12 seconds. |
| 240–271 | `0x0001 · 0x00 · 0x00` | Unique programme ID 1, avail number 0, expected avails 0. |
| 272–287 | `0x0000` | No descriptors. |
| 288–319 | `0xF763231D` | CRC field. CRC-32/MPEG-2 over the first 36 bytes, initialized to `0xFFFFFFFF` with polynomial `0x04C11DB7`, yields the same value. |

The CLI decode and its CRC check are preserved in
[fixed-clock.json](evidence/final/fixed-clock.json).

## 4. CUE tags and DATERANGE

`EXT-X-CUE-OUT`, `EXT-X-CUE-OUT-CONT`, and `EXT-X-CUE-IN` are industry
conventions for signalling a break and the progress through it.
`EXT-X-DATERANGE` is defined in RFC 8216. It names a range using a stable ID
and Program Date Time and can carry the SCTE35-OUT and SCTE35-IN sections.
The [captured manifest](evidence/final/snapshot-house.m3u8) shows both conventions.
[RFC 8216 §4.3.2.7](https://www.rfc-editor.org/rfc/rfc8216#section-4.3.2.7)

## 5. SSAI and SGAI cache behaviour

SSAI substitutes ad segment URLs per viewer, so replaying a cached manifest
across viewers can send the wrong pod and corrupt session accounting. SGAI
can move the viewer's ad decision to a separate asset-list request and serve
one primary manifest. This implementation embeds viewer parameters in the asset-list
URL inside the manifest and serves all live manifests with `no-cache`.
With the tested Nginx configuration all 600 playlist requests per feed went
to the origin. Shared media hit rates were above 97%. The SGAI asset-list
requests and session-specific SSAI ad segments had zero shared hits.
[Cache experiment](evidence/final/cache/summary.json)
