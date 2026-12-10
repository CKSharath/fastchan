"""Unit tests without FFmpeg: SCTE-35, timeline maths, playlists, ad decisions."""
import base64
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.etree import ElementTree

import pytest

from fastchan import hls, scte35
from fastchan.ads import AdServer
from fastchan.cli import main
from fastchan.config import Channel, DEFAULTS, EXAMPLE, _merge
from fastchan import monitor as live_monitor
from fastchan.epg import xmltv
from fastchan.monitor import parse
from fastchan.server import App
from fastchan.timeline import build
from scripts.check_channel import origin

SEG = 4


def segs(n, first=4.08):
    return [{"uri": f"{i:05d}.ts", "start": i * 4.0, "duration": first if i == 0 else 4.0} for i in range(n)]


@pytest.fixture()
def world(tmp_path):
    import tomllib
    data = _merge(DEFAULTS, tomllib.loads(EXAMPLE))
    ch = Channel(tmp_path, data)
    cat = {"segment_duration": SEG,
           "programs": {"codecs101": {"title": "Codecs 101", "segments": segs(10), "break_before_segment": [5], "break_duration": 16},
                        "campus-news": {"title": "Campus News", "segments": segs(8), "break_before_segment": [5], "break_duration": 12},
                        "robot-lab": {"title": "Robot Lab", "segments": segs(6), "break_before_segment": [], "break_duration": 16}},
           "ads": {"fest": {"duration": 8, "segments": segs(2, 4.0)}, "canteen": {"duration": 4, "segments": segs(1, 4.0)},
                   "library": {"duration": 12, "segments": segs(3, 4.0)}},
           "slate": {"segments": segs(15, 4.0), "duration": 60}}
    return ch, cat, build(ch, cat)


def test_crc_and_public_sample():
    # Also published in https://github.com/AudioDan/scte35-threefive.
    assert scte35.crc32_mpeg2(b"123456789") == 0x0376E6E7
    d = scte35.decode("/DAvAAAAAAAA///wBQb+dGKQoAAZAhdDVUVJSAAAjn+fCAgAAAAALKChijUCAKnMZ1g=")
    assert d.crc_ok and d.command_name == "time_signal" and d.descriptors[0]["identifier"] == "CUEI"


@pytest.mark.parametrize(("timing", "field"), [
    ("#EXTINF:4.000,\n", "PROGRAM-DATE-TIME"),
    ("#EXT-X-PROGRAM-DATE-TIME:2026-01-01T00:00:00Z\n", "EXTINF"),
    ("#EXT-X-PROGRAM-DATE-TIME:broken\n#EXTINF:4.000,\n", "PROGRAM-DATE-TIME"),
    ("#EXT-X-PROGRAM-DATE-TIME:2026-01-01T00:00:00Z\n#EXTINF:broken,\n", "EXTINF"),
])
def test_monitor_reports_invalid_live_timing(monkeypatch, capsys, timing, field):
    now = 0.0

    def sleep(seconds):
        nonlocal now
        now += seconds

    manifest = f"#EXTM3U\n#EXT-X-TARGETDURATION:4\n{timing}segment.ts\n"
    monkeypatch.setattr(live_monitor, "time", SimpleNamespace(monotonic=lambda: now, sleep=sleep))
    monkeypatch.setattr(live_monitor, "fetch", lambda url: (manifest, url))
    assert main(["monitor", "http://127.0.0.1/live.m3u8", "--no-fetch", "--seconds", "0.5"]) == 3
    result = json.loads(capsys.readouterr().out)
    assert not result["ok"] and any(field in message for message in result["errors"])


def test_xmltv_quotes_channel_metadata(world):
    ch, _, timeline = world
    ch["channel"]["id"] = """Campus "A" & "B's" channel"""
    ch["channel"]["name"] = "Campus & Community"
    guide = ElementTree.fromstring(xmltv(ch, timeline, timeline.epoch, hours=0.1))
    assert guide.find("channel").get("id") == ch["channel"]["id"]
    assert guide.findtext("channel/display-name") == ch["channel"]["name"]
    assert guide.findall("programme")
    assert all(item.get("channel") == ch["channel"]["id"] for item in guide.findall("programme"))


def test_status_break_uses_current_segment(world):
    ch, catalogue, timeline = world
    first_g = next(g for g, segment in enumerate(timeline.segs) if segment.brk is not None)
    segment, start = timeline.seg_at(first_g)
    _, end = timeline.seg_at(first_g + segment.brk_len)
    now = start
    with origin(App(ch, catalogue, timeline, clock=lambda: now)) as base:
        for now, expected, last_published in (
            (start - 0.01, False, first_g - 2),
            (start + 0.01, True, first_g - 1),
            (end - 0.01, True, first_g + segment.brk_len - 2),
            (end + 0.01, False, first_g + segment.brk_len - 1),
        ):
            with urlopen(f"{base}/status", timeout=3) as response:
                status = json.load(response)
            assert status["in_break"] is expected
            assert status["media_sequence_edge"] == last_published


def test_ssai_beacons_require_successful_get(world):
    ch, catalogue, timeline = world
    media = ch.work / "media" / "ads" / "library"
    media.mkdir(parents=True)
    (media / "00000.ts").write_bytes(b"\x47")
    (media / "00002.ts").write_bytes(b"\x47")
    app = App(ch, catalogue, timeline)
    completion = Event()
    beacon = app.ads.beacon

    def observe_beacon(sid, break_id, ad, event):
        beacon(sid, break_id, ad, event)
        if event == "complete":
            completion.set()

    app.ads.beacon = observe_beacon
    with origin(app) as base:
        first = f"{base}/ssai/ad/library/00000.ts?s=test&b=3&i=0&n=3"
        with urlopen(Request(first, method="HEAD"), timeout=3) as response:
            assert response.status == 200 and response.read() == b""
        with pytest.raises(HTTPError) as missing:
            urlopen(f"{base}/ssai/ad/library/missing.ts?s=test&b=3&i=2&n=3", timeout=3)
        assert missing.value.code == 404
        assert not app.ads.beacons
        for url in (first, first, f"{base}/ssai/ad/library/00002.ts?s=test&b=3&i=2&n=3"):
            with urlopen(url, timeout=3) as response:
                assert response.read() == b"\x47"
        assert completion.wait(timeout=3)
        with urlopen(f"{base}/ads/beacons", timeout=3) as response:
            events = [entry["event"] for entry in json.load(response)]
    assert events == ["impression", "midpoint", "complete"]


def test_splice_insert_roundtrip():
    b = scte35.splice_insert(7, True, pts=90000 * 12, duration=16.0)
    for form in (b, scte35.to_hex(b), scte35.to_b64(b)):
        d = scte35.decode(form)
        assert d.crc_ok and d.fields["out_of_network"] and d.fields["break_duration"] == 16.0
        assert d.fields["pts_seconds"] == 12.0 and d.fields["splice_event_id"] == 7
    bad = bytearray(b); bad[10] ^= 1
    assert not scte35.decode(bytes(bad)).crc_ok


def test_published_splice_insert():
    # https://github.com/futzu/threefive/blob/master/examples/spliceinsert/splice_insert.py
    cue = "/DAvAAAAAAAA///wFAVIAACPf+/+c2nALv4AUsz1AAAAAAAKAAhDVUVJAAABNWLbowo="
    d = scte35.decode(cue)
    assert d.crc_ok and d.command_name == "splice_insert"
    assert d.fields["splice_event_id"] == 0x4800008F
    assert d.fields["out_of_network"] and d.fields["auto_return"]
    assert d.fields["pts_time"] == 0x7369C02E
    assert d.fields["break_duration"] == pytest.approx(60.293567)


def test_published_time_signal():
    # https://github.com/futzu/threefive#cue-class
    cue = "/DBKAAAAAAAAAP/wBQb+YtC8/AA0AiZDVUVJAAAD6X/CAAD3W3ACEmJibG5kcHBobkQCAsGDpQIAAAAAAAEKQ1VFSRSAIyowMljRk9c="
    d = scte35.decode(cue)
    assert d.crc_ok and d.command_name == "time_signal"
    assert d.fields["pts_time"] == 0x62D0BCFC
    assert [(desc["tag"], desc["identifier"]) for desc in d.descriptors] == [(2, "CUEI"), (1, "CUEI")]


def test_timeline_shape(world):
    ch, cat, tl = world
    assert tl.breaks_per_loop == 2
    assert tl.n == 10 + 4 + 8 + 3 + 6           # programme segs + 16 s and 12 s breaks
    assert tl.seg_target == 4
    assert sum(s.disc for s in tl.segs) == tl.disc_per_loop


def test_window_across_loop_boundary(world):
    ch, cat, tl = world
    t_loop_end = tl.epoch + 5 * tl.loop_duration
    w1 = tl.window(t_loop_end - 1, 6)
    w2 = tl.window(t_loop_end + 4.5, 6)
    assert w2[0] > w1[0] and w2[-1] - w1[-1] in (1, 2)
    # discontinuity accounting must be consistent across the loop boundary
    for g in range(w1[0], w2[-1]):
        s, _ = tl.seg_at(g)
        assert tl.disc_before(g + 1) == tl.disc_before(g) + (1 if s.disc else 0)


def test_house_playlist_and_cues(world):
    ch, cat, tl = world
    # find a time just after the first break started
    g = next(i for i, s in enumerate(tl.segs) if s.brk == 0) + 5 * tl.n
    _, t0 = tl.seg_at(g)
    text = hls.house(tl, t0 + 9, 6)
    pl = parse(text, "http://x/")
    assert pl.media_seq == tl.window(t0 + 9, 6)[0]
    tags = [t for s in pl.segs for t in s["tags"]]
    out = [t for t in tags if "SCTE35-OUT=" in t][0]
    hexv = out.split("SCTE35-OUT=")[1]
    d = scte35.decode(hexv)
    assert d.crc_ok and d.fields["break_duration"] == 16.0
    assert any(t.startswith("#EXT-X-CUE-OUT-CONT") for t in tags)


def test_ads_targeting_and_determinism(world):
    ch, cat, tl = world
    ads = AdServer(ch, cat)
    india_mobile = ads.session("a", "IN", "mobile")
    us_tv = ads.session("b", "US", "tv")
    pod1 = ads.decide(india_mobile, 3, 16)
    assert pod1 == ads.decide(india_mobile, 3, 16)                 # cached / deterministic
    assert sum(cat["ads"][a]["duration"] for a in pod1) <= 16
    pod2 = ads.decide(us_tv, 3, 16)
    assert "fest" not in pod2 and "canteen" not in pod2            # geo=IN only, mobile only
    assert len(ads.pod_segments(pod1, 4)) == 4                     # always exactly fills the break


def test_ranges_keep_their_start_in_a_sliding_window(world):
    ch, cat, _ = world
    cat["slate"]["segments"][0]["duration"] = 4.08  # an existing catalog with muxer delay
    tl = build(ch, cat)
    start = next(i for i, s in enumerate(tl.segs) if s.brk == 0) + 2 * tl.n
    _, first = tl.seg_at(start)
    _, after_break = tl.seg_at(start + 4)
    _, next_start = tl.seg_at(start + 5)
    for render in (lambda now: hls.house(tl, now, 4), lambda now: hls.sgai(tl, now, 4, "test")):
        before = render(after_break + 0.1)
        after = render(next_start + 0.1)
        initial = next(t for t in before.splitlines() if "SCTE35-OUT=" in t)
        assert initial in after.splitlines()
        cue_in = next(t for t in after.splitlines() if "SCTE35-IN=" in t)
        assert f'START-DATE="{hls.iso(first)}"' in cue_in
        assert f'END-DATE="{hls.iso(after_break)}",DURATION=16.080,' in cue_in
        assert "#EXT-X-CUE-OUT:" not in after
        interstitials = [t for t in before.splitlines() if "X-ASSET-LIST" in t]
        assert all(t in after.splitlines() and "X-RESUME-OFFSET=16.080" in t for t in interstitials)
    assert "X-ASSET-LIST" not in hls.sgai(tl, tl.seg_at(start + 8)[1] + 0.1, 4, "test")


def test_ads_cap_is_atomic_and_expires(world, monkeypatch):
    ch, cat, _ = world
    ch["ads"]["frequency_cap_per_hour"] = 1
    ads = AdServer(ch, cat)
    session = ads.session("viewer", "US", "tv")
    eligible = ads.eligible
    start = Barrier(2)
    second_read = Event()
    reads = []

    def overlap_eligibility(session, now):
        result = eligible(session, now)
        reads.append(result)
        if len(reads) == 1:
            second_read.wait(0.25)
        else:
            second_read.set()
        return result

    def decide(break_id):
        start.wait(timeout=3)
        return ads.decide(session, break_id, 12, now=0)

    with monkeypatch.context() as patch:
        patch.setattr(ads, "eligible", overlap_eligibility)
        with ThreadPoolExecutor(max_workers=2) as pool:
            pods = dict(zip((1, 2), pool.map(decide, (1, 2))))
    assert sorted(pods.values()) == [[], ["library"]]
    blocked = next(bid for bid, pod in pods.items() if not pod)
    assert ads.decide(session, blocked, 12, now=3600) == []
    assert ads.decide(session, 3, 12, now=3599) == []
    assert ads.decide(session, 4, 12, now=3600) == ["library"]
    assert ads.pod_segments([], 3) == [("slate", "slate", i, 0) for i in range(3)]


def test_ssai_keeps_numbering(world):
    ch, cat, tl = world
    ads = AdServer(ch, cat)
    g = next(i for i, s in enumerate(tl.segs) if s.brk == 0) + 9 * tl.n
    _, t0 = tl.seg_at(g)
    now = t0 + 10
    a, b = parse(hls.house(tl, now, 6), "http://x/"), parse(hls.ssai(tl, now, 6, ads, "s1", "IN", "mobile"), "http://x/")
    assert (a.media_seq, a.disc_seq, len(a.segs)) == (b.media_seq, b.disc_seq, len(b.segs))
    assert any("/ssai/ad/" in s["uri"] for s in b.segs)
    c = parse(hls.sgai(tl, now, 6, "s1"), "http://x/")
    assert any("com.apple.hls.interstitial" in t for s in c.segs for t in s["tags"])


def test_per_break_durations_and_randomized_rotation(tmp_path):
    import tomllib
    from fastchan.config import validate
    from fastchan.media import load_catalog

    data = _merge(DEFAULTS, tomllib.loads(EXAMPLE))
    data["program"] = [{
        "id": "p1", "title": "Show", "file": "p1.mp4", "breaks": [12.0, 24.0], "break_duration": [4, 20],
    }]
    data["schedule"] = {"order": ["p1"]}
    data["ad"] = [
        {"id": "a1", "file": "a1.mp4", "targeting": {"device": ["laptop"]}},
        {"id": "a2", "file": "a2.mp4", "targeting": {"device": ["laptop"]}},
        {"id": "a20", "file": "a20.mp4", "targeting": {}},
    ]
    ch = Channel(tmp_path, data)
    assert validate(ch) == []
    cat = {
        "segment_duration": SEG,
        "programs": {"p1": {"title": "Show", "segments": segs(10), "break_before_segment": [3, 6], "break_duration": [4, 20]}},
        "ads": {
            "a1": {"duration": 4, "segments": segs(1, 4.0)},
            "a2": {"duration": 4, "segments": segs(1, 4.0)},
            "a20": {"duration": 20, "segments": segs(5, 4.0)},
        },
        "slate": {"segments": segs(15, 4.0), "duration": 60},
    }
    ch.work.mkdir(parents=True, exist_ok=True)
    (ch.work / "catalog.json").write_text(json.dumps(cat))
    loaded = load_catalog(ch)
    tl = build(ch, loaded)
    assert tl.breaks_per_loop == 2
    assert [s.brk_dur for s in tl.segs if s.brk is not None] == [4.0, 20.0, 20.0, 20.0, 20.0, 20.0]

    ads = AdServer(ch, loaded)
    first_picks = set()
    for i in range(12):
        s = ads.session(f"s{i}", device="laptop")
        assert ads.decide(s, 0, 20) == ["a20"]
        p1 = ads.decide(s, 1, 4)
        p2 = ads.decide(s, 2, 4)
        assert sorted(p1 + p2) == ["a1", "a2"]
        first_picks.add(p1[0])
    assert first_picks == {"a1", "a2"}
