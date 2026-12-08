"""Replay identical ad breaks using uniform and mixed media profiles in Chrome."""

import argparse
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright

from fastchan.config import load
from fastchan.media import detect_breaks, duration, load_catalog
from fastchan.timeline import build
from scripts.browser_checks import CDN
from scripts.check_channel import origin, phased_origin, save_json


def build_variant(ch, cat, root):
    shutil.copytree(ch.work / "media", root / "media")
    pid = next(p for p in ch["schedule"]["order"] if cat["programs"][p]["break_before_segment"])
    program = ch.program(pid)
    source = ch.file(program["file"])
    total = duration(source)
    source_fps = ch["profile"]["fps"]
    cuts = program["breaks"]
    if cuts == "auto":
        cuts = detect_breaks(source)
    times = sorted({round(t * source_fps) / source_fps
                    for t in [*(k * ch.seg for k in range(1, int(total // ch.seg) + 1)), *cuts]
                    if 0 < round(t * source_fps) / source_fps < total - 0.5 / source_fps})
    cut_list = ",".join(f"{time:.4f}" for time in times)
    folder = root / "media" / pid
    for file in folder.glob("*.ts"):
        file.unlink()
    subprocess.run([
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-vf", "scale=480:270:force_original_aspect_ratio=decrease,pad=480:270:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p",
        "-af", "aresample=44100,aformat=channel_layouts=stereo", "-c:v", "libx264", "-profile:v", "main",
        "-preset", "veryfast", "-g", str(30 * ch.seg), "-keyint_min", str(30 * ch.seg), "-sc_threshold", "0",
        "-force_key_frames", cut_list, "-segment_time_delta", "0.017", "-c:a", "aac",
        "-f", "segment", "-segment_format", "mpegts", "-segment_times", cut_list, str(folder / "%05d.ts"),
    ], check=True)
    expected = sorted(s["uri"] for s in cat["programs"][pid]["segments"])
    actual = sorted(path.name for path in folder.glob("*.ts"))
    assert actual == expected, "the mixed profile must have the same cuts and segment count as the control"
    return pid


def play(browser, ch, cat, hls_script, output, label, focus):
    context = browser.new_context()
    if hls_script:
        context.route(CDN, lambda route: route.fulfill(path=hls_script, content_type="application/javascript"))
    page = context.new_page()
    page.add_init_script("""(() => {
        window.mediaEvents = [];
        for (const event of ['playing','waiting','stalled','error']) {
            document.addEventListener(event, (e) => {
                if (e.target.tagName !== 'VIDEO') return;
                mediaEvents.push({event, time: performance.now(), mediaTime: e.target.currentTime});
            }, true);
        }
    })()""")
    with origin(phased_origin(ch, cat, build(ch, cat))) as base:
        page.goto(base, wait_until="load")
        page.wait_for_function("typeof Hls !== 'undefined' && Hls.version === '1.7.4'")
        page.evaluate("""() => {
            hls.on(Hls.Events.FRAG_CHANGED, (_, data) => mediaEvents.push({
                event: 'fragment', time: performance.now(), mediaTime: document.querySelector('video').currentTime,
                uri: data.frag.url, sequence: data.frag.sn, cc: data.frag.cc
            }));
            hls.on(Hls.Events.ERROR, (_, data) => mediaEvents.push({
                event: 'hls-error', time: performance.now(), details: data.details, fatal: data.fatal
            }));
        }""")
        completed = True
        try:
            page.wait_for_function("""(pid) => {
                const slate = mediaEvents.findIndex(e => e.uri?.includes('/media/slate/'));
                return slate >= 0 && mediaEvents.slice(slate + 1).some(e => e.uri?.includes('/media/' + pid + '/'));
            }""", arg=focus, timeout=60000)
        except BrowserTimeout:
            completed = False
        log = page.locator("#log").inner_text()
        events = page.evaluate("window.mediaEvents")
    context.close()
    result = {"chrome": browser.version, "variant": label, "programme": focus, "resumed": completed,
              "events": events, "hls_log": log}
    save_json(output / f"{label}.json", result)
    print(label, "resumed:", completed, "HLS errors:", [x for x in events if x["event"] == "hls-error"], flush=True)


def play_vlc(vlc, ch, cat, output, label, focus):
    log = (output / f"vlc-{label}.log").resolve()
    with origin(phased_origin(ch, cat, build(ch, cat))) as base:
        run = subprocess.Popen([
            vlc, "--ignore-config", "--no-one-instance", "--intf", "dummy", "--vout", "dummy", "--aout", "dummy",
            "--file-logging", f"--logfile={log}", "-vv", "--run-time=45", base + "/channel/live.m3u8", "vlc://quit",
        ], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            exit_code = run.wait(timeout=55)
        except subprocess.TimeoutExpired:
            run.terminate()
            exit_code = run.wait(timeout=10)
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    fetched = [re.search(r"/media/[^ ?]+\.ts", line) for line in lines]
    media = list(dict.fromkeys(match[0] for match in fetched if match))
    # Ignore the already-available programme fragments before the first slate.
    slate = next((i for i, url in enumerate(media) if "/media/slate/" in url), len(media))
    resumed = any(f"/media/{focus}/" in url for url in media[slate + 1:])
    result = {"exit_code": exit_code, "saw_post_break_programme_request": resumed, "media_requests": media,
              "transport_discontinuity_lines": sum("TS discontinuity" in line for line in lines),
              "audio_decoder_activations": sum("using audio decoder module" in line for line in lines),
              "video_decoder_activations": sum("using video decoder module" in line for line in lines)}
    save_json(output / f"vlc-{label}.json", result)
    print(f"VLC {label}: {result}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hls-script", type=Path)
    parser.add_argument("--vlc", help="Path to VLC for a headless decoder and transport comparison")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    ch = load(args.config)
    cat = load_catalog(ch)
    with TemporaryDirectory(prefix="fastchan-mixed-") as directory:
        root = Path(directory)
        focus = build_variant(ch, cat, root)
        if args.vlc:
            play_vlc(args.vlc, ch, cat, args.out, "conformed", focus)
        else:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome", headless=True)
                play(browser, ch, cat, args.hls_script, args.out, "conformed", focus)
                ch["channel"]["work_dir"] = str(root)
                play(browser, ch, cat, args.hls_script, args.out, "mixed-profile", focus)
                browser.close()
                return
        ch["channel"]["work_dir"] = str(root)
        play_vlc(args.vlc, ch, cat, args.out, "mixed-profile", focus)


if __name__ == "__main__":
    main()
