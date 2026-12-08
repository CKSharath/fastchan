"""HTTP origin: live playlists (house / SSAI / SGAI), media, ads API, EPG, status, player page."""
from __future__ import annotations

import json
import mimetypes
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import hls
from .ads import AdServer
from .config import Channel
from .epg import listings, xmltv
from .timeline import Timeline

PLAYER = Path(__file__).with_name("player.html")


class App:
    def __init__(self, ch: Channel, cat: dict, tl: Timeline, clock=time.time):
        self.ch, self.cat, self.tl, self.clock = ch, cat, tl, clock
        self.ads = AdServer(ch, cat, beacon_log=ch.work / "beacons.jsonl")
        self.size = int(ch["channel"]["window_segments"])
        self.started = clock()
        self.requests = 0


def make_handler(app: App):
    media_root = app.ch.work / "media"

    class H(BaseHTTPRequestHandler):
        server_version = "fastchan/0.1"

        def log_message(self, fmt, *args):  # quiet; stats are in /status
            pass

        def _send(self, code: int, body: bytes | str, ctype: str, cache: str = "no-cache"):
            b = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", cache)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(b)

        def _file(self, p: Path) -> bool:
            try:
                p = p.resolve()
                p.relative_to(media_root.resolve())
            except (ValueError, OSError):
                self._send(403, "forbidden", "text/plain")
                return False
            if not p.is_file():
                self._send(404, "not found", "text/plain")
                return False
            ctype = "video/mp2t" if p.suffix == ".ts" else (mimetypes.guess_type(p.name)[0] or "application/octet-stream")
            self._send(200, p.read_bytes(), ctype, cache="max-age=3600")
            return True

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            app.requests += 1
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            path, now = u.path, app.clock()
            m3u8 = "application/vnd.apple.mpegurl"
            sid = q.get("session") or q.get("s") or ""
            if path in ("/", "/index.html", "/player.html"):
                return self._send(200, PLAYER.read_text(), "text/html; charset=utf-8")
            if path == "/channel/live.m3u8":
                return self._send(200, hls.house(app.tl, now, app.size), m3u8)
            if path == "/ssai/live.m3u8":
                if not sid:  # new viewer: redirect to a session URL (as real SSAI services do)
                    sid = uuid.uuid4().hex[:12]
                    loc = f"/ssai/live.m3u8?session={sid}&geo={q.get('geo', '')}&device={q.get('device', '')}"
                    self.send_response(302)
                    self.send_header("Location", loc)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                return self._send(200, hls.ssai(app.tl, now, app.size, app.ads, sid, q.get("geo", ""), q.get("device", "")), m3u8)
            if path == "/sgai/live.m3u8":
                return self._send(200, hls.sgai(app.tl, now, app.size, sid or "anon", q.get("geo", ""), q.get("device", "")), m3u8)
            if path == "/sgai/assets.json":
                sess = app.ads.session(sid or "anon", q.get("geo", ""), q.get("device", ""))
                bid, dur = int(q.get("b", 0)), float(q.get("d", 0))
                pod = app.ads.decide(sess, bid, dur, now)
                assets = [{"URI": f"/vod/ad/{a}.m3u8?s={sid}&b={bid}", "DURATION": float(app.cat["ads"][a]["duration"])}
                          for a in pod]
                for a in pod:
                    app.ads.beacon(sid or "anon", bid, a, "decision")
                return self._send(200, json.dumps({"ASSETS": assets}), "application/json")
            if path.startswith("/vod/ad/") and path.endswith(".m3u8"):
                aid = path[len("/vod/ad/"):-len(".m3u8")]
                if aid not in app.cat["ads"]:
                    return self._send(404, "no such ad", "text/plain")
                return self._send(200, hls.vod_playlist(app.cat["ads"][aid]["segments"], f"/media/ads/{aid}/",
                                                        app.tl.seg_target), m3u8)
            if path.startswith("/ssai/ad/"):
                _, _, _, aid, fname = path.split("/", 4)
                served = self._file(media_root / "ads" / aid / fname)
                if served and self.command == "GET":
                    index, count = int(q.get("i", 0)), int(q.get("n", 0))
                    break_id = int(q.get("b", -1))
                    ad_session = q.get("s", "")
                    event = app.ads.quartile_event(index, count)
                    if event:
                        app.ads.beacon(ad_session, break_id, aid, event)
                    if count and index == count - 1:
                        app.ads.beacon(ad_session, break_id, aid, "complete")
                return
            if path.startswith("/media/"):
                return self._file(media_root / path[len("/media/"):])
            if path == "/ads/decision":
                sess = app.ads.session(q.get("session", "debug"), q.get("geo", ""), q.get("device", ""))
                pod = app.ads.decide(sess, int(q.get("break", 0)), float(q.get("duration", 16)), now)
                return self._send(200, json.dumps({"session": sess.sid, "break": int(q.get("break", 0)), "pod": pod,
                                                   "durations": [app.cat["ads"][a]["duration"] for a in pod]}),
                                  "application/json")
            if path == "/ads/beacons":
                return self._send(200, json.dumps(app.ads.beacons[-200:]), "application/json")
            if path == "/epg.xml":
                return self._send(200, xmltv(app.ch, app.tl, now - 3600, float(q.get("hours", 24))), "application/xml")
            if path == "/status":
                pid, s, e = app.tl.program_at(now)
                live_edge = app.tl.live_edge(now)
                current, _ = app.tl.seg_at(live_edge)
                return self._send(200, json.dumps({
                    "channel": app.ch["channel"]["name"], "now": hls.iso(now), "program": pid,
                    "program_start": hls.iso(s), "program_end": hls.iso(e),
                    "in_break": now >= app.tl.epoch and current.brk is not None,
                    "media_sequence_edge": live_edge - 1, "loop_duration_s": round(app.tl.loop_duration, 3),
                    "segments_per_loop": app.tl.n, "breaks_per_loop": app.tl.breaks_per_loop,
                    "sessions": len(app.ads.sessions), "beacons": len(app.ads.beacons), "requests": app.requests,
                    "up_s": round(now - app.started, 1),
                    "next": [{"title": x["title"], "start": hls.iso(x["start"])} for x in listings(app.ch, app.tl, now, 1)][:4],
                }, indent=1), "application/json")
            self._send(404, "not found", "text/plain")

    return H


def serve(app: App, host: str = "0.0.0.0", port: int = 8090) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), make_handler(app))
    httpd.daemon_threads = True
    return httpd
