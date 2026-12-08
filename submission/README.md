# Campus FAST Channel submission

Both channels run with the three credited university videos in
`campus-team/assets/`. The project includes the original synthetic demo
for a quick smoke test.

- [Engineering report](REPORT.md)
- [Part A trend scan](TRENDS.md)
- [Five assignment answers](ANSWERS.md)
- [Programme sources and licences](../campus-team/assets/README.md)
- [Hand-labelled break points](BREAK-LABELS.md)

## Run from the project directory

Use Python 3.11 or later and FFmpeg and FFprobe 6 or later with libx264.
The Bash workflow on Windows uses Ubuntu in WSL with native Linux tools on PATH.

```bash
make install
source .venv/bin/activate
fastchan doctor
make test
make selftest
```

For PowerShell with Windows FFmpeg and FFprobe on PATH, use the Windows venv.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\Activate.ps1
```

With the environment active, prepare the catalogues and run the two serve
commands in separate terminals. Open [Campus FAST](http://127.0.0.1:8090/)
and [Campus FAST After Class](http://127.0.0.1:8091/).

```bash
python -m fastchan -c campus-team/channel.toml prepare
python -m fastchan -c campus-team/channel-2.toml prepare
python -m fastchan -c campus-team/channel.toml serve --host 127.0.0.1 --port 8090
python -m fastchan -c campus-team/channel-2.toml serve --host 127.0.0.1 --port 8091
```

## Evidence index

| Requirement | Evidence |
|---|---|
| Automated tests and starter self-test | [Pytest output](evidence/final/tests.txt), [self-test output](evidence/fresh-selftest.txt) |
| M1–M2 · Cues and media preparation | [Unit fixtures](../tests/test_units.py), [source probes](evidence/final/source-profiles.json), [catalogue](evidence/final/catalog.json), [prepare log](evidence/final/prepare.log), [profile checks](evidence/final/profiles.json), [captured cue](evidence/final/fixed-clock.json) |
| M3 · Ten-minute monitors | [House](evidence/final/house-monitor.json), [SSAI](evidence/final/ssai-monitor.json), [SGAI](evidence/final/sgai-monitor.json), [Chrome house playback](evidence/final/browser/house.json), [sequence and restart check](evidence/final/fixed-clock.json) |
| M4 · SSAI | [Beacons](evidence/final/beacons.jsonl), [30-second capture](evidence/final/ssai-recording.ts), [recording verification](evidence/final/record.json) |
| M5 · SGAI | [Filled break](evidence/final/browser/sgai-filled.webm), [filled trace](evidence/final/browser/sgai-filled.json), [no-fill break](evidence/final/browser/sgai-no-fill.webm), [no-fill trace](evidence/final/browser/sgai-no-fill.json) |
| M6 · XMLTV | [Guide](evidence/final/epg.xml), [DTD check](evidence/final/epg-dtd-validation.txt), [timeline comparison](evidence/final/epg-timeline.txt) |
| M7 · Experiments | [Splice traces](evidence/final/splice/), [break detection](evidence/final/break-detection/break-detection.json), [beacon cases](evidence/final/browser/), [Nginx counts](evidence/final/cache/summary.json), [latency trials](evidence/final/latency/latency-trials.csv), [assignment answers](ANSWERS.md) |
| Stretch · Second channel | [Coexistence check](evidence/final-2/coexistence.json), [documented launch ports](evidence/final-2/launch-ports.json), [guide](evidence/final-2/epg.xml), [DTD check](evidence/final-2/epg-dtd-validation.txt), [house monitor](evidence/final-2/house-monitor.json), [SSAI monitor](evidence/final-2/ssai-monitor.json), [SGAI monitor](evidence/final-2/sgai-monitor.json) |

## Repeat the checks

Use a fresh output directory for each run. Both channels reuse the source
files and have separate prepared media directories.

```bash
python -m scripts.check_channel --config campus-team/channel.toml --out submission/evidence/recheck --seconds 600
xmllint --noout --dtdvalid submission/evidence/final/xmltv.dtd submission/evidence/recheck/epg.xml
python -m scripts.check_channel --config campus-team/channel-2.toml --out submission/evidence/recheck-2 --seconds 600
```

Copy `xmltv.dtd` alongside a new XMLTV export if the validator uses the
relative document type declaration. Chrome, VLC, Nginx, Playwright and
PySceneDetect are used for experiments. The channel runs with Python and FFmpeg.

```bash
python -m pip install playwright==1.65.3 scenedetect==0.7.4
python -m playwright install ffmpeg
python -m scripts.browser_checks --config campus-team/channel.toml --out submission/evidence/recheck/browser
python -m scripts.splice_experiment --config campus-team/channel.toml --out submission/evidence/recheck/splice
python -m scripts.break_experiment --config campus-team/channel.toml --labels submission/final-break-labels.json --out submission/evidence/recheck/breaks
python -m scripts.cache_experiment --config campus-team/channel.toml --out submission/evidence/recheck/cache
python -m scripts.latency_experiment --config campus-team/channel.toml --out submission/evidence/recheck/latency
```

Use `--vlc /path/to/vlc` on the splice script to repeat the headless VLC checks.
Use `--hls-script` on the Chrome scripts to supply a local copy of hls.js 1.7.4.
