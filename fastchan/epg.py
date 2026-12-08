"""XMLTV electronic programme guide (the format FAST platforms ingest)."""
from __future__ import annotations

import datetime as dt
from xml.sax.saxutils import escape, quoteattr

from .config import Channel
from .timeline import Timeline


def _xt(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y%m%d%H%M%S +0000")


def listings(ch: Channel, tl: Timeline, start: float, hours: float) -> list[dict]:
    out, t, end = [], start, start + hours * 3600
    while t < end:
        pid, s, e = tl.program_at(t)
        p = ch.program(pid)
        out.append({"id": pid, "title": p["title"], "start": s, "stop": e, "description": p.get("description", ""),
                    "genre": p.get("genre", "")})
        t = e + 1e-3
    return out


def xmltv(ch: Channel, tl: Timeline, start: float, hours: float = 24) -> str:
    cid = quoteattr(ch["channel"]["id"])
    lang = quoteattr(ch["channel"].get("language", "en"))
    L = ['<?xml version="1.0" encoding="UTF-8"?>', '<!DOCTYPE tv SYSTEM "xmltv.dtd">',
         '<tv generator-info-name="fastchan">',
         f'  <channel id={cid}><display-name>{escape(ch["channel"]["name"])}</display-name></channel>']
    for it in listings(ch, tl, start, hours):
        L.append(f'  <programme start="{_xt(it["start"])}" stop="{_xt(it["stop"])}" channel={cid}>')
        L.append(f'    <title lang={lang}>{escape(it["title"])}</title>')
        if it["description"]:
            L.append(f'    <desc lang={lang}>{escape(it["description"])}</desc>')
        if it["genre"]:
            L.append(f'    <category lang={lang}>{escape(it["genre"])}</category>')
        L.append("  </programme>")
    L.append("</tv>")
    return "\n".join(L) + "\n"
