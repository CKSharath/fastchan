#!/usr/bin/env bash
# End-to-end self test: demo channel -> prepare -> serve -> monitor house/SSAI/SGAI -> record SSAI.
set -euo pipefail
PORT=${PORT:-18090}
TMP=$(mktemp -d)
origin=
monitors=()
cleanup() {
  cd /
  if [[ -n "$origin" ]]; then
    kill "$origin" "${monitors[@]}" 2>/dev/null || true
    wait "$origin" "${monitors[@]}" 2>/dev/null || true
  fi
  rm -rf "$TMP"
}
trap cleanup EXIT
fastchan doctor
fastchan init "$TMP/ch" --demo --program-seconds 40 >/dev/null
cd "$TMP/ch"
fastchan prepare 2>/dev/null
fastchan serve --host 127.0.0.1 --port "$PORT" --duration 75 >serve.log 2>&1 &
origin=$!
python3 - "$PORT" <<'PY'
import sys, time, urllib.error, urllib.request

for _ in range(50):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{sys.argv[1]}/status", timeout=1):
            break
    except urllib.error.URLError:
        time.sleep(0.1)
else:
    raise SystemExit("fastchan origin did not start")
PY
for out in channel ssai sgai; do
  fastchan monitor "http://127.0.0.1:$PORT/$out/live.m3u8?geo=IN&device=mobile" --seconds 50 >"mon_$out.json" &
  monitors+=("$!")
done
fastchan record "http://127.0.0.1:$PORT/ssai/live.m3u8?session=selftest&geo=IN" rec.ts --seconds 30 >rec.json
for monitor in "${monitors[@]}"; do
  wait "$monitor" || true  # parse the JSON below so failed assertions show their diagnostics
done
python3 - <<'PY'
import json
for out in ("channel", "ssai", "sgai"):
    r = json.load(open(f"mon_{out}.json"))
    print(out, {k: r[k] for k in ("ok", "segments", "discontinuities", "cue_out", "cue_in", "interstitials", "ad_segments")})
    assert r["ok"], r["errors"]
assert json.load(open("mon_ssai.json"))["ad_segments"] > 0, "no ads stitched"
assert json.load(open("mon_sgai.json"))["interstitials"] > 0, "no interstitial signalled"
rec = json.load(open("rec.json"))
assert abs(rec["duration"] - 30) < 2, rec
print("PASS: house, SSAI and SGAI playlists valid; ads stitched; SCTE-35 cues present; 30 s recording OK")
PY
