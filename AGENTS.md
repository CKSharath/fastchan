# Instructions for AI coding agents

Goal: install `fastchan`, build the demo channel and prove all three outputs
(house, SSAI, SGAI) are valid live HLS. Everything runs offline with FFmpeg.

## Install and verify (copy exactly)

```bash
cd mini_projects/13-fast-channel
ffmpeg -hide_banner -encoders | grep -q libx264 && echo x264-ok
make install
make test        # expect: 8 passed (~65 s)
make selftest    # expect last line: PASS: house, SSAI and SGAI playlists valid; ...
```

## Rules

- `fastchan serve` blocks: run it in the background or with `--duration N`.
- `fastchan monitor URL --seconds N` is the acceptance test for any playlist change:
  it must report `"ok": true` (exit 0) for `/channel`, `/ssai` and `/sgai`.
- The timeline is a pure function of wall-clock time. Do not add per-request state to
  playlist generation except the per-session ad decisions in `ads.py`.
- Break segments always carry `EXT-X-DISCONTINUITY` so DISCONTINUITY-SEQUENCE is the
  same for every session; keep it that way (see docs/DESIGN.md §4).
- Ad and break durations must be multiples of `segment_duration`.
- After changing `scte35.py`, `tests/test_units.py::test_crc_and_public_sample` must pass
  (it decodes a published SCTE-35 sample).
- Standard library only; no new runtime dependencies.

## Where to change things

| Task | File |
|------|------|
| break detection, conform profile | `fastchan/media.py` |
| live window / numbering | `fastchan/timeline.py` |
| playlist tags | `fastchan/hls.py` |
| ad decisions / beacons | `fastchan/ads.py` |
| HTTP endpoints | `fastchan/server.py` (+ docs/INTERFACE.md §3) |
