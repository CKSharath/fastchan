#  fastchan — A FAST Channel with SCTE-35, SSAI and SGAI

A miniature Free Ad-Supported Streaming TV (FAST) channel implementation featuring live HLS playout, SCTE-35 ad-break signalling, Server-Side Ad Insertion (SSAI), Server-Guided Ad Insertion (SGAI), and an XMLTV Electronic Programme Guide (EPG).

The project explores two major streaming industry trends: automated FAST channel operations and advertising in Connected TV (CTV).

See [docs/TRENDS.md](docs/TRENDS.md) for the trend scan and additional project ideas.

## 1. Features

1. **Media Preparation**
   - Conforms programmes, advertisements and slate videos to a common encoding profile.
   - Uses FFmpeg to encode and segment media into MPEG-TS (`.ts`) files.
   - Supports manually specified ad-break timestamps and automatic break detection using black frames and silence.

2. **Live Playout**
   - Converts the programme schedule into a continuous timeline.
   - Loops the schedule using wall-clock time.
   - Generates live HLS playlists with sliding windows, MEDIA-SEQUENCE, DISCONTINUITY-SEQUENCE and PROGRAM-DATE-TIME.
   - Uses a stateless timeline so multiple origins can calculate the same playout position.

3. **SCTE-35 Signalling**
   - Generates real, CRC-checked SCTE-35 `splice_insert` messages.
   - Signals advertisement breaks using `EXT-X-DATERANGE` with SCTE35-OUT/IN.
   - Also supports `EXT-X-CUE-OUT`, `EXT-X-CUE-OUT-CONT` and `EXT-X-CUE-IN`.

4. **Server-Side Ad Insertion (SSAI)**
   - Creates per-viewer advertising sessions.
   - Includes a toy Ad Decision Server (ADS).
   - Supports geographic and device targeting, weighted selection and frequency caps.
   - Records server-side impression and quartile delivery beacons.

5. **Server-Guided Ad Insertion (SGAI)**
   - Implements HLS Interstitials.
   - Uses `CLASS="com.apple.hls.interstitial"`.
   - Resolves advertisement asset lists at break time.
   - Allows the player to fetch and play advertisements separately from the main programme stream.

6. **Monitoring and EPG**
   - Generates an XMLTV Electronic Programme Guide.
   - Provides a channel status API.
   - Includes a live HLS playlist monitor.
   - Provides a browser-based player to compare House, SSAI and SGAI playback.

## 2. Architecture

```text
             assets/*.mp4
                   |
                   v
        +----------------------+
        |    MEDIA PREPARE     |
        | FFmpeg conforming    |
        | Break detection     |
        | TS segmentation     |
        +----------------------+
                   |
                   v
              catalog.json
                   |
                   v
        +----------------------+
        |   TIMELINE ENGINE    |
        | Schedule + wallclock |
        | Programme + ad slots |
        +----------------------+
                   |
          +--------+--------+
          |        |        |
          v        v        v
       HOUSE     SSAI      SGAI
          |        |        |
       Slate     Ads     Interstitials
       SCTE-35   Stitched  Asset lists
          |        |        |
          +--------+--------+
                   |
                   v
             LIVE HLS OUTPUT

     Additional endpoints:
     /epg.xml | /status | /ads/decision
                   |
                   v
             Browser Player
```

### HLS endpoints

| Endpoint | Description |
|---|---|
| `/channel/live.m3u8` | House channel with slate and SCTE-35 signalling |
| `/ssai/live.m3u8` | Per-viewer stream with advertisements stitched server-side |
| `/sgai/live.m3u8` | Main stream with HLS Interstitial signalling |
| `/sgai/assets.json` | Resolves SGAI advertisement assets |
| `/epg.xml` | XMLTV programme guide |
| `/status` | Current channel and playout status |
| `/ads/decision` | Advertisement decision endpoint |
| `/ads/beacons` | Advertisement delivery beacon records |

## 3. Requirements

| Requirement | Version / Details |
|---|---|
| Python | 3.11 or newer |
| FFmpeg | Version 6 or newer |
| ffprobe | Installed and available in PATH |
| libx264 | Required FFmpeg video encoder |
| Browser | Modern browser for the player |
| Git | Optional, for version control |

Python dependencies use the standard library, with pytest as an optional dependency for testing.

Verify the media tools:

```powershell
python --version
ffmpeg -version
ffprobe -version
ffmpeg -encoders | findstr libx264
```

## 4. Installation

The repository root contains:

```text
campus-fast-main/
├── campus-team/
├── docs/
├── fastchan/
├── mychannel/
├── postman/
├── scripts/
├── submission/
├── tests/
├── Makefile
├── pyproject.toml
└── README.md
```

Run all installation commands from the repository root.

### Windows — PowerShell

**Step 1: Navigate to the project**

```powershell
cd campus-fast-main
```

**Step 2: Create a virtual environment**

```powershell
python -m venv .venv
```

**Step 3: Activate it**

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

**Step 4: Install the project and testing dependencies**

```powershell
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
```

**Step 5: Verify installation**

```powershell
fastchan --version
fastchan doctor
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
make install
```

## 5. Testing

### Windows — PowerShell

Run the unit and integration test suite:

```powershell
python -m pytest -q tests
```

### Linux / macOS

```bash
make test
```

### End-to-end self-test

The supplied `scripts/selftest.sh` uses Bash and Unix process-management commands.

Run it using Linux, WSL or Git Bash:

```bash
bash scripts/selftest.sh
```

It performs the following checks:

- Creates a synthetic demo channel.
- Prepares the media.
- Starts the HLS origin.
- Monitors House, SSAI and SGAI playlists.
- Checks advertisement stitching and interstitial signalling.
- Records an SSAI stream.
- Verifies the results and reports PASS.

On Windows PowerShell, the equivalent checks can be performed manually using the commands in the Usage section.

## 6. Usage

### Step 1: Create a demo channel (optional)

From the repository root:

```powershell
fastchan init demo-channel --demo
```

This creates a new directory containing a demo configuration and synthetic programme, advertisement and slate assets.

Do not use this command on an existing channel unless you intend to create a separate demo or replace its configuration using `--force`.

### Step 2: Open the channel directory

For the existing campus channel:

```powershell
cd mychannel
```

The directory contains:

```text
mychannel/
├── assets/
│   ├── campus-news.mp4
│   ├── codecs101.mp4
│   ├── robot-lab.mp4
│   ├── ad_canteen.mp4
│   ├── ad_fest.mp4
│   ├── ad_library.mp4
│   └── slate.mp4
└── channel.toml
```

### Step 3: Prepare media

```powershell
fastchan prepare
```

This operation:

1. Reads the channel configuration.
2. Detects or loads programme ad-break timestamps.
3. Conforms media to the configured profile.
4. Generates MPEG-TS segments.
5. Prepares advertisement and slate segments.
6. Writes the media catalog to `.fastchan/catalog.json`.

### Step 4: Generate the EPG

```powershell
fastchan epg
```

Generate XMLTV output:

```powershell
fastchan epg --xml
```

### Step 5: Start the channel

```powershell
fastchan serve
```

Open the browser player:

http://localhost:8090/

The player provides three playback modes:

- House (SCTE-35)
- SSAI
- SGAI (Interstitials)

Press `Ctrl+C` in the server terminal to stop the channel.

## 7. Using Your Own Videos

Place your MP4 files inside the channel's `assets/` directory.

Edit `channel.toml` to register them as programmes or advertisements.

### Example programme

```toml
[[program]]
id = "technology"
title = "Technology Updates"
description = "Latest technology news"
genre = "Technology"
file = "assets/technology.mp4"
breaks = [30.0, 90.0]
break_duration = 16
```

### Example advertisement

```toml
[[ad]]
id = "new-ad"
advertiser = "Example Advertiser"
file = "assets/new-ad.mp4"
targeting = { geo = ["IN"], device = [] }
weight = 2
```

Add the programme ID to the schedule:

```toml
[schedule]
order = ["codecs101", "campus-news", "robot-lab", "technology"]
```

After editing the configuration, run:

```powershell
fastchan prepare
```

Restart the server if it is already running.

## 8. Advertisement Break Detection

The application supports two methods of defining programme breaks.

### Manual break timestamps

Specify break positions in seconds:

```toml
breaks = [30.0, 75.0, 120.0]
```

This inserts breaks at the specified programme positions.

Disable breaks:

```toml
breaks = []
```

### Automatic break detection

```toml
breaks = "auto"
```

The application uses FFmpeg filters:

- `blackdetect` to identify black video intervals.
- `silencedetect` to identify silent audio intervals.

Overlapping black and silent intervals are treated as potential advertisement break locations.

The detection parameters include:

| Parameter | Default |
|---|---:|
| Minimum interval duration | 0.4 seconds |
| Black pixel threshold | 0.10 |
| Silence threshold | -50 dB |
| Minimum break spacing | 15 seconds |
| Edge exclusion | 5 seconds |

This is a heuristic-based detection method, not AI-based content recognition.

### Advertisement break duration

Configure the default duration:

```toml
[ads]
default_break_duration = 16
frequency_cap_per_hour = 2
```

Override it for an individual programme:

```toml
break_duration = 12
```

Break durations must be multiples of the configured segment duration.

The slate must contain enough complete segments for the longest configured break.

## 9. Testing the Live Streams

Keep the channel server running in one terminal.

Open another PowerShell terminal, activate the virtual environment and run:

### Check channel status

```powershell
curl.exe http://localhost:8090/status
```

### Monitor House

```powershell
fastchan monitor "http://localhost:8090/channel/live.m3u8" --seconds 60
```

### Monitor SSAI

```powershell
fastchan monitor "http://localhost:8090/ssai/live.m3u8?geo=IN&device=mobile" --seconds 60
```

### Monitor SGAI

```powershell
fastchan monitor "http://localhost:8090/sgai/live.m3u8?geo=IN&device=mobile" --seconds 60
```

### Record the SSAI stream

```powershell
fastchan record "http://localhost:8090/ssai/live.m3u8?session=test&geo=IN" out.ts --seconds 60
```

### Inspect the House playlist

```powershell
curl.exe -s http://localhost:8090/channel/live.m3u8
```

### Inspect the SSAI playlist

```powershell
curl.exe -s "http://localhost:8090/ssai/live.m3u8?geo=IN"
```

### Inspect the SGAI playlist

```powershell
curl.exe -s http://localhost:8090/sgai/live.m3u8
```

### Decode an SCTE-35 message

```powershell
fastchan scte35 decode 0xFC302500000000000000FFF014050000002A7FEFFE000DBBA0FE001B7740000100000000B45BABF9
```

VLC and ffplay can play the House and SSAI HLS URLs. For SGAI interstitial playback, use the browser player with hls.js 1.6 or newer, or Safari/AVPlayer.

## 10. Project Structure

```text
fastchan/
├── scte35.py       SCTE-35 splice_insert/time_signal encoding,
│                   decoding and CRC-32/MPEG-2
├── media.py        Demo asset generation, break detection,
│                   media conforming and TS segmentation
├── timeline.py     Programme scheduling, looping timeline
│                   and live-window calculations
├── hls.py          House, SSAI and SGAI playlist generation
├── ads.py          Ad decision server, sessions,
│                   frequency caps and delivery beacons
├── epg.py          XMLTV Electronic Programme Guide
├── server.py       HTTP origin, APIs and player hosting
├── monitor.py      Live playlist validation
├── player.html     Browser-based HLS player
├── config.py       Channel configuration loading
└── cli.py          Command-line interface

docs/
├── TRENDS.md       Industry trends and project ideas
├── ASSIGNMENT.md   Student brief and milestones
├── DESIGN.md       Technical design and implementation
└── INTERFACE.md    CLI, configuration and HTTP API

tests/
├── test_units.py
└── test_integration.py

mychannel/
├── assets/         Programme, advertisement and slate videos
└── channel.toml    Channel configuration

campus-team/
├── assets/
└── channel.toml    Campus team configuration variants

scripts/
└── selftest.sh     End-to-end demonstration and validation
```

## 11. Generated Files

After running `fastchan prepare`, the following files are generated:

```text
mychannel/
└── .fastchan/
    ├── catalog.json
    ├── media/
    │   ├── codecs101/
    │   ├── campus-news/
    │   ├── robot-lab/
    │   ├── ads/
    │   └── slate/
    └── beacons.jsonl
```

- `catalog.json`: Prepared media metadata, segment information and ad-break positions.
- `media/`: Conformed MPEG-TS segments.
- `beacons.jsonl`: Advertisement delivery beacon records, generated during playback.

## 12. Technical References

| Document | Description |
|---|---|
| [docs/TRENDS.md](docs/TRENDS.md) | Streaming industry trends and project suggestions |
| [docs/ASSIGNMENT.md](docs/ASSIGNMENT.md) | Assignment requirements, milestones and grading |
| [docs/DESIGN.md](docs/DESIGN.md) | Timeline mathematics, SCTE-35, SSAI and SGAI |
| [docs/INTERFACE.md](docs/INTERFACE.md) | CLI commands, configuration and HTTP API |
| [AGENTS.md](AGENTS.md) | Development instructions for AI coding agents |
| [submission/README.md](submission/README.md) | Campus team configurations, results and evidence |

---

**fastchan** — A miniature implementation of a continuous FAST channel with live HLS playout, SCTE-35 signalling, SSAI, SGAI and programme scheduling.