"""Verify real Chrome playback and compare SSAI media time with fetch beacons."""

import argparse
from pathlib import Path
import time
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright

from fastchan.config import load
from fastchan.media import load_catalog
from fastchan.timeline import build
from scripts.check_channel import origin, phased_origin, save_json


CDN = "https://cdn.jsdelivr.net/npm/hls.js@1.7.4"


def record_case(browser, ch, cat, tl, output, script, name, mode, action, no_fill=False):
    app = phased_origin(ch, cat, tl)
    if no_fill:
        app.ads.ads.clear()
    network = []
    errors = []
    seconds_into_ad = None
    context = browser.new_context(
        viewport={"width": 1000, "height": 640},
        record_video_dir=output if name.startswith("sgai") else None,
    )
    if script:
        context.route(CDN, lambda route: route.fulfill(path=script, content_type="application/javascript"))
    page = context.new_page()
    video = page.video
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda response: network.append({
        "url": response.url, "status": response.status, "wall_time": time.time(),
    }))
    with origin(app) as base:
        try:
            page.goto(base, wait_until="load")
            page.wait_for_function("typeof Hls !== 'undefined' && Hls.version === '1.7.4'")
            if mode != "house":
                page.locator(f'button[data-m="{mode}"]').click()
            page.evaluate("""() => {
                window.playbackEvents = [];
                const v = document.querySelector('video');
                const save = (event, frag = null) => playbackEvents.push({
                  event, time: Date.now() / 1000, mediaTime: v.currentTime,
                  state: document.querySelector('#state').textContent, fragment: frag
                });
                for (const event of ['playing','pause','seeking','seeked','waiting']) {
                  v.addEventListener(event, () => save(event));
                }
                for (const event of ['FRAG_CHANGED','INTERSTITIAL_STARTED','INTERSTITIAL_ASSET_STARTED',
                                     'INTERSTITIAL_ASSET_ENDED','INTERSTITIAL_ENDED']) {
                  if (Hls.Events[event]) hls.on(Hls.Events[event], (_, data) => save(event, data.frag?.url));
                }
            }""")
            page.wait_for_function("document.querySelector('video').currentTime > 0.1", timeout=25000)
            if mode == "sgai":
                page.wait_for_function("document.querySelector('#log').textContent.includes('interstitial ended')",
                                       timeout=60000)
                page.wait_for_function("""() => {
                    const ended = playbackEvents.findIndex(e => e.event === 'INTERSTITIAL_ENDED');
                    return ended >= 0 && playbackEvents.slice(ended + 1).some(e =>
                        e.event === 'FRAG_CHANGED' && e.fragment?.includes('/media/') &&
                        !e.fragment.includes('/media/slate/') && !e.fragment.includes('/media/ads/'));
                }""", timeout=50000)   # no-fill: the 28 s house slate must play out first
            if mode == "ssai":
                page.wait_for_function("document.querySelector('#state').textContent === 'AD'", timeout=55000)
                if action == "stop":
                    ad_start = page.evaluate("""() => playbackEvents.find(e =>
                        e.event === 'FRAG_CHANGED' && e.fragment?.includes('/ssai/ad/'))
                    """)
                    page.wait_for_function("""(start) => {
                        const video = document.querySelector('video');
                        const fragment = playbackEvents.findLast(e => e.event === 'FRAG_CHANGED');
                        return !video.paused && fragment?.fragment === start.fragment &&
                            video.currentTime >= start.mediaTime + 1.5;
                    }""", arg=ad_start, timeout=8000)
                    seconds_into_ad = page.evaluate("""(start) => {
                        const video = document.querySelector('video');
                        const fragment = playbackEvents.findLast(e => e.event === 'FRAG_CHANGED');
                        if (fragment?.fragment !== start.fragment) return null;
                        video.pause();
                        return video.currentTime - start.mediaTime;
                    }""", ad_start)
                    page.wait_for_timeout(3000)
                elif action == "seek":
                    page.evaluate("""() => {
                        const video = document.querySelector('video');
                        window.manualSeekAt = Date.now() / 1000;
                        video.currentTime = Math.max(video.seekable.start(0), video.currentTime - 4);
                    }""")
                    page.wait_for_function("playbackEvents.some(e => e.event === 'seeked' && e.time >= manualSeekAt)",
                                           timeout=8000)
                elif action == "reload":
                    page.evaluate("sessionStorage.setItem('beforeReload', JSON.stringify(playbackEvents))")
                    page.reload(wait_until="load")
                    page.locator('button[data-m="ssai"]').click()
                    page.wait_for_function("document.querySelector('video').currentTime > 0.1", timeout=15000)
                else:
                    page.wait_for_function("document.querySelector('#state').textContent !== 'AD'", timeout=35000)
        except BrowserTimeout as error:
            errors.append(str(error).splitlines()[0])
        finally:
            sources = [entry for entry in network if entry["url"].startswith(base)]
            assets = [r for r in sources if "/sgai/assets.json?" in r["url"]]
            asset_playlists = [r for r in sources if "/vod/ad/" in r["url"]]
            sessions = {
                parse_qs(urlparse(r["url"]).query).get("session", [""])[0]
                for r in sources if f"/{mode}/live.m3u8?" in r["url"]
            }
            player_log = page.locator("#log").inner_text()
            report = {
                "browser": browser.version, "case": name, "synthetic_clock_phase": True, "errors": errors,
                "sessions": sorted(sessions), "asset_list_requests": assets, "asset_playlists": asset_playlists,
                "playing_events": page.evaluate("window.playbackEvents || JSON.parse(sessionStorage.getItem('beforeReload') || '[]')"),
                "beacons": list(app.ads.beacons), "network": sources, "player_log": player_log,
                "media_time": page.locator("video").evaluate("(video) => video.currentTime"),
            }
            if action == "stop":
                report["seconds_into_ad_at_pause"] = seconds_into_ad
            (output / f"{name}.log").write_text(player_log, encoding="utf-8")
            save_json(output / f"{name}.json", report)
            context.close()
        if video:
            video.save_as(output / f"{name}.webm")
            video.delete()
    passed = not errors and report["media_time"] > 0
    if mode == "sgai":
        passed &= bool(assets) and ("interstitial ended" in player_log)
        passed &= bool(asset_playlists) != no_fill
        if not no_fill:
            passed &= any(e["event"] == "INTERSTITIAL_ASSET_STARTED" for e in report["playing_events"])
    if mode == "ssai":
        passed &= any(x["event"] == "impression" for x in report["beacons"])
    if action == "stop":
        passed &= seconds_into_ad is not None and seconds_into_ad >= 1.5
    print(f"{name}: {'PASS' if passed else 'FAIL'}, {len(sources)} responses, {len(report['beacons'])} beacons", flush=True)
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hls-script", type=Path, help="Local copy of the exact pinned hls.js build")
    parser.add_argument("--case", choices=("all", "sgai", "beacons", "beacon-seek", "house"), default="all")
    args = parser.parse_args()
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    ch = load(args.config)
    cat = load_catalog(ch)
    tl = build(ch, cat)
    cases = []
    if args.case in ("all", "house"):
        cases.append(("house", "house", "play", False))
    if args.case in ("all", "sgai"):
        cases.extend([("sgai-filled", "sgai", "play", False), ("sgai-no-fill", "sgai", "play", True)])
    if args.case in ("all", "beacons"):
        cases.extend((f"beacon-{action}", "ssai", action, False) for action in ("play", "stop", "seek", "reload"))
    if args.case == "beacon-seek":
        cases.append(("beacon-seek", "ssai", "seek", False))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        checks = [record_case(browser, ch, cat, tl, output, args.hls_script, *case) for case in cases]
        browser.close()
    return 0 if all(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
