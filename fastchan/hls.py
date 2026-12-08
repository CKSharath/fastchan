"""Live HLS playlist rendering for the three outputs:

house : the channel as produced, slate in breaks, SCTE-35 markers (what a FAST
        platform receives from the playout).
ssai  : server-side ad insertion - break segments replaced per viewer session.
sgai  : server-guided ad insertion - house playlist + HLS Interstitials
        (EXT-X-DATERANGE CLASS="com.apple.hls.interstitial"); the player fetches ads.
"""
from __future__ import annotations

import datetime as dt
from urllib.parse import quote

from . import scte35
from .ads import AdServer
from .timeline import Timeline


def iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def pts90k(t: float) -> int:
    return int(round(t * 90000)) % (1 << 33)


def _header(tl: Timeline, first: int, version: int = 6) -> list[str]:
    return ["#EXTM3U", f"#EXT-X-VERSION:{version}", f"#EXT-X-TARGETDURATION:{tl.seg_target}",
            f"#EXT-X-MEDIA-SEQUENCE:{first}", f"#EXT-X-DISCONTINUITY-SEQUENCE:{tl.disc_before(first)}",
            "#EXT-X-INDEPENDENT-SEGMENTS"]


def _cue_tags(tl: Timeline, g: int, t0: float, first: int) -> list[str]:
    """SCTE-35 signalling in the two common HLS dialects: CUE-OUT/IN and DATERANGE SCTE35-OUT/IN."""
    s, _ = tl.seg_at(g)
    out: list[str] = []
    if s.brk is not None:
        bid = tl.break_id(g)
        _, start = tl.seg_at(g - s.brk_pos)
        if s.brk_pos == 0 or g == first:
            hexout = scte35.to_hex(scte35.splice_insert(bid, True, pts=pts90k(start), duration=s.brk_dur))
            out.append(f'#EXT-X-DATERANGE:ID="break-{bid}",START-DATE="{iso(start)}",PLANNED-DURATION={s.brk_dur:.3f},'
                       f'SCTE35-OUT={hexout}')
        if s.brk_pos == 0:
            out.append(f"#EXT-X-CUE-OUT:DURATION={s.brk_dur:.3f}")
        else:
            elapsed = t0 - start
            out.append(f"#EXT-X-CUE-OUT-CONT:ElapsedTime={elapsed:.3f},Duration={s.brk_dur:.3f}")
    elif s.cue_in:
        prev_bid = tl.break_id(g - 1)
        prev, _ = tl.seg_at(g - 1)
        _, start = tl.seg_at(g - prev.brk_len)
        hexin = scte35.to_hex(scte35.splice_insert(prev_bid, False, pts=pts90k(t0)))
        out.append(f'#EXT-X-DATERANGE:ID="break-{prev_bid}",START-DATE="{iso(start)}",END-DATE="{iso(t0)}",'
                   f'DURATION={t0 - start:.3f},SCTE35-IN={hexin}')
        out.append("#EXT-X-CUE-IN")
    return out


def house(tl: Timeline, now: float, size: int, base: str = "") -> str:
    win = tl.window(now, size)
    if not win:
        return "\n".join(_header(tl, 0)) + "\n"
    L = _header(tl, win[0])
    for g in win:
        s, t0 = tl.seg_at(g)
        if s.disc:
            L.append("#EXT-X-DISCONTINUITY")
        L.append(f"#EXT-X-PROGRAM-DATE-TIME:{iso(t0)}")
        L += _cue_tags(tl, g, t0, win[0])
        L += [f"#EXTINF:{s.duration:.3f},", base + s.uri]
    return "\n".join(L) + "\n"


def ssai(tl: Timeline, now: float, size: int, ads: AdServer, sid: str, geo: str = "", device: str = "") -> str:
    """Same window/numbering as `house`, but break segments are replaced per session.
    Every break segment carries a DISCONTINUITY in the house feed too, so the
    DISCONTINUITY-SEQUENCE is identical whatever ads a session gets."""
    sess = ads.session(sid, geo, device)
    win = tl.window(now, size)
    if not win:
        return "\n".join(_header(tl, 0)) + "\n"
    L = _header(tl, win[0])
    pods: dict[int, list] = {}
    for g in win:
        s, t0 = tl.seg_at(g)
        if s.disc:
            L.append("#EXT-X-DISCONTINUITY")
        L.append(f"#EXT-X-PROGRAM-DATE-TIME:{iso(t0)}")
        L += _cue_tags(tl, g, t0, win[0])
        uri = s.uri
        if s.brk is not None:
            bid = tl.break_id(g)
            if bid not in pods:
                pods[bid] = ads.pod_segments(ads.decide(sess, bid, s.brk_dur, now), s.brk_len)
            kind, aid, i, count = pods[bid][s.brk_pos]
            if kind == "ad":
                fname = ads.cat["ads"][aid]["segments"][i]["uri"]
                uri = f"/ssai/ad/{aid}/{fname}?s={quote(sid)}&b={bid}&i={i}&n={count}"
            else:
                uri = f"/media/slate/{ads.cat['slate']['segments'][i % len(ads.cat['slate']['segments'])]['uri']}"
        L += [f"#EXTINF:{s.duration:.3f},", uri]
    return "\n".join(L) + "\n"


def sgai(tl: Timeline, now: float, size: int, sid: str, geo: str = "", device: str = "") -> str:
    """House playlist + one HLS Interstitial per break. The player asks /sgai/assets for the ads
    (late binding) and resumes the primary content X-RESUME-OFFSET seconds later."""
    win = tl.window(now, size)
    if not win:
        return "\n".join(_header(tl, 0, version=7)) + "\n"
    L = _header(tl, win[0], version=7)
    for g in win:
        s, t0 = tl.seg_at(g)
        if s.disc:
            L.append("#EXT-X-DISCONTINUITY")
        L.append(f"#EXT-X-PROGRAM-DATE-TIME:{iso(t0)}")
        if s.brk is not None and (s.brk_pos == 0 or g == win[0]):
            bid = tl.break_id(g)
            break_start = g - s.brk_pos
            _, start = tl.seg_at(break_start)
            _, end = tl.seg_at(break_start + s.brk_len)
            offset = end - start
            q = f"b={bid}&d={s.brk_dur:g}&s={quote(sid)}&geo={quote(geo)}&device={quote(device)}"
            L.append(f'#EXT-X-DATERANGE:ID="ad-{bid}",CLASS="com.apple.hls.interstitial",START-DATE="{iso(start)}",'
                     f'DURATION={offset:.3f},X-ASSET-LIST="/sgai/assets.json?{q}",'
                     f'X-RESUME-OFFSET={offset:.3f},X-RESTRICT="SKIP,JUMP",CUE="ONCE"')
        L += _cue_tags(tl, g, t0, win[0])
        L += [f"#EXTINF:{s.duration:.3f},", s.uri]
    return "\n".join(L) + "\n"


def vod_playlist(segments: list[dict], prefix: str, target: int) -> str:
    """VOD media playlist for one ad (used by SGAI asset lists)."""
    L = ["#EXTM3U", "#EXT-X-VERSION:3", f"#EXT-X-TARGETDURATION:{target}", "#EXT-X-PLAYLIST-TYPE:VOD",
         "#EXT-X-MEDIA-SEQUENCE:0"]
    for s in segments:
        L += [f"#EXTINF:{s['duration']:.3f},", prefix + s["uri"]]
    L.append("#EXT-X-ENDLIST")
    return "\n".join(L) + "\n"
