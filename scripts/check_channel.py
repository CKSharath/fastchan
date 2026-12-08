"""Prepare and gather reproducible evidence for one local FAST channel."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time
from urllib.request import urlopen
import xml.etree.ElementTree as ET

from fastchan import hls, scte35
from fastchan.config import load
from fastchan.epg import listings, xmltv
from fastchan.media import load_catalog
from fastchan.monitor import monitor, parse
from fastchan.server import App, serve
from fastchan.timeline import build


FEEDS = {
    "house": "/channel/live.m3u8",
    "ssai": "/ssai/live.m3u8?geo=IN&device=mobile",
    "sgai": "/sgai/live.m3u8?session=qa-sgai&geo=IN&device=mobile",
}


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


@contextmanager
def origin(app):
    with serve(app, "127.0.0.1", 0) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def get(url):
    with urlopen(url, timeout=10) as response:
        return response.read().decode("utf-8")


def phased_origin(ch, cat, tl):
    """Run at normal speed starting seven seconds before the first break."""
    break_index = next(i for i, segment in enumerate(tl.segs) if segment.brk is not None)
    _, cue = tl.seg_at(tl.n * 2 + break_index)
    started = time.monotonic()
    app = App(ch, cat, tl, clock=lambda: cue - 7 + time.monotonic() - started)
    app.ads.beacon_log = None
    return app


def check_clock(ch, cat, tl, output):
    first = next(i for i, segment in enumerate(tl.segs) if segment.brk is not None)
    g = tl.n * 2 + first
    _, cue_start = tl.seg_at(g)
    now = tl.seg_at(g + 1)[1] + 0.1
    app = App(ch, cat, tl, clock=lambda: now)
    app.ads.beacon_log = None
    manifests = {}
    with origin(app) as base:
        for name, path in FEEDS.items():
            manifest = get(base + path)
            (output / f"snapshot-{name}.m3u8").write_text(manifest, encoding="utf-8")
            manifests[name] = parse(manifest, base)
        guide_xml = get(base + "/epg.xml?hours=1.5")
        status = json.loads(get(base + "/status"))
        same = {name: (p.media_seq, p.disc_seq, len(p.segs)) for name, p in manifests.items()}
        assert len(set(same.values())) == 1, same
        assert any("/ssai/ad/" in s["uri"] for s in manifests["ssai"].segs)
        sgai = (output / "snapshot-sgai.m3u8").read_text(encoding="utf-8")
        other = get(base + "/sgai/live.m3u8?session=other&geo=US&device=tv")
        assert sgai != other, "expected viewer-specific asset-list URIs"
        assert status["program"] == tl.program_at(now)[0]
        assert ET.fromstring(guide_xml).find("channel").get("id") == ch["channel"]["id"]
    before = (output / "snapshot-house.m3u8").read_text(encoding="utf-8")
    restart = App(ch, cat, build(ch, cat), clock=lambda: now)
    assert restart.ads.sessions == {}
    with origin(restart) as base:
        assert get(base + FEEDS["house"]) == before
    cue = next(line.rsplit("SCTE35-OUT=", 1)[1] for line in before.splitlines() if "SCTE35-OUT=" in line)
    decoded = scte35.decode(cue)
    assert decoded.crc_ok and decoded.fields["pts_time"] == hls.pts90k(cue_start)
    save_json(output / "fixed-clock.json", {
        "snapshot_epoch_s": now, "sequences": same, "status": status, "house_unchanged_after_restart": True,
        "ssai_sessions_reset_after_restart": True, "sgai_varies_by_viewer": True,
        "cue_out_hex": cue, "cue_out": decoded.to_dict(),
    })


def check_media(ch, cat, output):
    assets = [(ch.work / "media" / pid, row["segments"]) for pid, row in cat["programs"].items()]
    assets.extend((ch.work / "media" / "ads" / aid, row["segments"]) for aid, row in cat["ads"].items())
    assets.append((ch.work / "media" / "slate", cat["slate"]["segments"]))
    signatures = {}
    for folder, segments in assets:
        probe = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries",
            "stream=codec_type,codec_name,profile,width,height,r_frame_rate,sample_rate,channel_layout",
            "-of", "json", str(folder / segments[0]["uri"]),
        ], text=True)
        signatures[str(folder.relative_to(ch.work))] = json.loads(probe)["streams"]
    first = next(iter(signatures.values()))
    assert all(streams == first for streams in signatures.values()), signatures
    video, audio = first
    assert (video["codec_name"], video["profile"], audio["codec_name"], audio["sample_rate"], audio["channel_layout"]) == (
        "h264", "Main", "aac", "48000", "stereo")
    profile = ch["profile"]
    assert (video["width"], video["height"], video["r_frame_rate"]) == (
        profile["width"], profile["height"], f'{profile["fps"]}/1')
    save_json(output / "profiles.json", signatures)


def check_guide(ch, tl, output):
    now = time.time()
    xml = xmltv(ch, tl, now, 3)
    (output / "epg.xml").write_text(xml, encoding="utf-8")
    programmes = ET.fromstring(xml).findall("programme")
    assert len(programmes) == len(listings(ch, tl, now, 3))
    for row, node in zip(listings(ch, tl, now, 3), programmes):
        assert node.findtext("title") == row["title"]
        assert node.attrib["channel"] == ch["channel"]["id"]
        for field in ("start", "stop"):
            assert node.attrib[field] == time.strftime("%Y%m%d%H%M%S +0000", time.gmtime(row[field]))
    (output / "epg-timeline.txt").write_text(f"{len(programmes)} XMLTV programmes match the timeline.\n", encoding="utf-8")


def live_checks(ch, cat, tl, seconds, output):
    app = App(ch, cat, tl)
    app.ads.beacon_log = output / "beacons.jsonl"
    app.ads.beacon_log.write_text("", encoding="utf-8")
    results = {}
    with origin(app) as base, ThreadPoolExecutor(max_workers=4) as executor:
        tasks = {name: executor.submit(monitor, base + path, seconds) for name, path in FEEDS.items()}
        recording = executor.submit(subprocess.run, [
            sys.executable, "-m", "fastchan", "record", base + "/ssai/live.m3u8?session=qa-record&geo=IN&device=mobile",
            str(output / "ssai-recording.ts"), "--seconds", "30",
        ], capture_output=True, text=True, timeout=120)
        for name, task in tasks.items():
            results[name] = task.result()
            save_json(output / f"{name}-monitor.json", results[name])
            print(f"{name}: {results[name]['ok']}, {results[name]['segments']} segments", flush=True)
        record = recording.result()
        if record.stderr:
            (output / "record-errors.txt").write_text(record.stderr, encoding="utf-8")
        record.check_returncode()
        (output / "record.json").write_text(record.stdout, encoding="utf-8")
        assert abs(json.loads(record.stdout)["duration"] - 30) < 2
        assert all(result["ok"] for result in results.values()), results
        assert all(result["cue_out"] and result["cue_in"] for result in results.values())
        assert results["ssai"]["ad_segments"] and results["sgai"]["interstitials"]
        assert any(row["event"] == "impression" for row in app.ads.beacons)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=600)
    args = parser.parse_args()
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    versions = [sys.version.splitlines()[0]]
    for tool in ("ffmpeg", "ffprobe"):
        versions.append(subprocess.check_output([tool, "-version"], text=True).splitlines()[0])
    (output / "tool-versions.txt").write_text("\n".join(versions) + "\n", encoding="utf-8")
    command = [sys.executable, "-m", "fastchan", "-c", str(args.config), "prepare"]
    preparation = subprocess.run(command, capture_output=True, text=True, encoding="utf-8")
    (output / "prepare.log").write_text(preparation.stderr, encoding="utf-8")
    preparation.check_returncode()
    (output / "prepare.json").write_text(preparation.stdout, encoding="utf-8")
    ch = load(args.config)
    cat = load_catalog(ch)
    tl = build(ch, cat)
    save_json(output / "catalog.json", cat)
    assert tl.breaks_per_loop, "configure reviewed break timestamps before collecting channel evidence"
    check_media(ch, cat, output)
    check_guide(ch, tl, output)
    check_clock(ch, cat, tl, output)
    live_checks(ch, cat, tl, args.seconds, output)


if __name__ == "__main__":
    main()
