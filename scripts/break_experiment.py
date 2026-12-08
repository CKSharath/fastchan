"""Score two black/silence configurations and a shot detector against labelled cuts."""

import argparse
import csv
import json
from pathlib import Path

from scenedetect import ContentDetector, detect

from fastchan.config import load
from fastchan.media import detect_breaks
from scripts.check_channel import save_json


def score(labels, detections, tolerance):
    remaining = set(range(len(labels)))
    matches = []
    false_positives = []
    for detection in sorted(detections):
        eligible = [i for i in remaining if abs(detection - labels[i]) <= tolerance]
        if not eligible:
            false_positives.append(detection)
            continue
        # Match the earliest eligible label. On the sorted time axis this leaves
        # later labels available for detections that cannot match the earlier one.
        index = min(eligible, key=lambda i: (labels[i], i))
        remaining.remove(index)
        matches.append({"label_s": labels[index], "detection_s": detection})
    return {
        "matches": matches, "false_positives_s": false_positives,
        "false_negatives_s": [labels[i] for i in sorted(remaining)],
        "precision": len(matches) / len(detections) if detections else None,
        "recall": len(matches) / len(labels) if labels else None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--labels", type=Path, required=True, help="JSON object mapping programme IDs to seconds")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--tolerance", type=float, default=1.0)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    ch = load(args.config)
    labels = json.loads(args.labels.read_text(encoding="utf-8"))
    programmes = {p["id"]: ch.file(p["file"]) for p in ch["program"]}
    if set(labels) != set(programmes):
        parser.error("provide a reviewed array of labels for each programme ID")
    data = {"tolerance_s": args.tolerance, "programmes": {}}
    for pid, path in programmes.items():
        if not isinstance(labels[pid], list) or not all(isinstance(t, (int, float)) for t in labels[pid]):
            parser.error(f"{pid}: labels must be a JSON array of times in seconds")
        cuts = {
            "default": detect_breaks(path),
            "tuned": detect_breaks(path, min_gap=0.25, pixel_threshold=0.15, silence_db=-40),
            "shot_boundary": [start.seconds for start, _ in detect(str(path), ContentDetector(threshold=27))
                              if start.seconds > 0],
        }
        data["programmes"][pid] = {
            "labels_s": labels[pid], "methods": {
                name: {"detections_s": values, **score(labels[pid], values, args.tolerance)}
                for name, values in cuts.items()
            },
        }
    save_json(args.out / "break-detection.json", data)
    with (args.out / "break-detection.csv").open("w", newline="", encoding="utf-8") as file:
        rows = csv.writer(file)
        rows.writerow(["programme", "method", "matched", "false_positives", "false_negatives", "precision", "recall"])
        for pid, result in data["programmes"].items():
            for name, row in result["methods"].items():
                rows.writerow([pid, name, len(row["matches"]), len(row["false_positives_s"]),
                               len(row["false_negatives_s"]), row["precision"], row["recall"]])


if __name__ == "__main__":
    main()
