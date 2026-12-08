"""End-to-end with FFmpeg: demo assets -> prepare -> serve -> monitor house/SSAI/SGAI (~60 s)."""
import json
import shutil
import socket
import threading

import pytest

from fastchan.cli import main
from fastchan.config import load
from fastchan.media import load_catalog
from fastchan.monitor import monitor
from fastchan.server import App, serve
from fastchan.timeline import build

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def test_channel_end_to_end(tmp_path, monkeypatch, capsys):
    root = tmp_path / "ch"
    assert main(["init", str(root), "--demo", "--program-seconds", "24"]) == 0
    monkeypatch.chdir(root)
    assert main(["prepare"]) == 0
    rep = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert rep["breaks_per_loop"] >= 2, rep
    ch = load("channel.toml")
    cat = load_catalog(ch)
    assert all(p["break_before_segment"] for p in cat["programs"].values()), "every demo programme has a break"
    assert all(s["duration"] == 4 for ad in cat["ads"].values() for s in ad["segments"])
    assert all(s["duration"] == 4 for s in cat["slate"]["segments"][:4])
    app = App(ch, cat, build(ch, cat))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    httpd = serve(app, "127.0.0.1", port)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        results = {}
        def run(name, path):
            results[name] = monitor(f"http://127.0.0.1:{port}{path}", seconds=45)
        ts = [threading.Thread(target=run, args=(n, p)) for n, p in
              (("house", "/channel/live.m3u8"), ("ssai", "/ssai/live.m3u8?geo=IN&device=mobile"),
               ("sgai", "/sgai/live.m3u8?session=t"))]
        for thread in ts:
            thread.start()
        try:
            assert main(["record", f"http://127.0.0.1:{port}/ssai/live.m3u8?session=record&geo=IN&device=mobile",
                         "record.ts", "--seconds", "30"]) == 0
            recorded = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
            assert abs(recorded["duration"] - 30) < 2, recorded
        finally:
            for thread in ts:
                thread.join()
    finally:
        httpd.shutdown()
    for name, r in results.items():
        assert r["ok"], (name, r["errors"])
        assert r["cue_out"] + r["cue_in"] >= 1, (name, r)      # a 24 s programme has a break every ~40 s
    assert results["ssai"]["ad_segments"] >= 1
    assert results["sgai"]["interstitials"] >= 1
    assert any(b["event"] == "impression" for b in app.ads.beacons)
