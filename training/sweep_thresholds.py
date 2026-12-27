"""Validation-only confidence-threshold calibration for a frozen checkpoint.

Predictions are generated once at a permissive confidence and then filtered at
each requested operating threshold. This avoids retraining and keeps matching
at a fixed IoU threshold for a fair precision/recall comparison.
"""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import cv2
from ultralytics import YOLO

from evaluate_detector import CLASS_NAMES, DATASET_ROOT, iou_xyxy, read_ground_truth


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def parse_args():
    parser = argparse.ArgumentParser(description="Sweep operating confidence thresholds on validation only")
    parser.add_argument("--model", required=True)
    parser.add_argument("--imgsz", type=int, required=True)
    parser.add_argument("--thresholds", type=float, nargs="+", default=[.15, .20, .25, .30, .35, .40, .45, .50])
    parser.add_argument("--match-iou", type=float, default=.50)
    parser.add_argument("--nms-iou", type=float, default=.70)
    parser.add_argument("--out", type=Path, required=True)
    return parser.parse_args()


def score(truths, predictions, iou_threshold):
    """Class-aware TP/FP/FN matching at a fixed IoU."""
    candidates = sorted(
        ((iou_xyxy(t["box"], p["box"]), ti, pi)
        for ti, t in enumerate(truths) for pi, p in enumerate(predictions)
        if t["class_id"] == p["class_id"]), reverse=True,
    )
    used_truth, used_pred = set(), set()
    tp = Counter()
    for overlap, ti, pi in candidates:
        if overlap < iou_threshold or ti in used_truth or pi in used_pred:
            continue
        used_truth.add(ti); used_pred.add(pi); tp[truths[ti]["class_id"]] += 1
    fp, fn = Counter(), Counter()
    for pi, prediction in enumerate(predictions):
        if pi not in used_pred: fp[prediction["class_id"]] += 1
    for ti, truth in enumerate(truths):
        if ti not in used_truth: fn[truth["class_id"]] += 1
    return tp, fp, fn


def main():
    args = parse_args()
    if args.out.exists():
        raise SystemExit(f"Refusing to overwrite existing report directory: {args.out}")
    args.out.mkdir(parents=True)
    model = YOLO(args.model)
    cached = []
    for image_path in sorted((DATASET_ROOT / "images" / "val").glob("*")):
        image = cv2.imread(str(image_path))
        height, width = image.shape[:2]
        truths = read_ground_truth(DATASET_ROOT / "labels" / "val" / f"{image_path.stem}.txt", width, height)
        result = model.predict(image, imgsz=args.imgsz, conf=.001, iou=args.nms_iou, verbose=False)[0]
        predictions = [{"class_id": int(b.cls[0]), "confidence": float(b.conf[0]), "box": [float(v) for v in b.xyxy[0]]} for b in result.boxes]
        cached.append((truths, predictions))

    summary, per_class = [], []
    for threshold in args.thresholds:
        total_tp = total_fp = total_fn = 0
        class_tp, class_fp, class_fn = Counter(), Counter(), Counter()
        for truths, predictions in cached:
            tp, fp, fn = score(truths, [p for p in predictions if p["confidence"] >= threshold], args.match_iou)
            class_tp.update(tp); class_fp.update(fp); class_fn.update(fn)
        for class_id, name in enumerate(CLASS_NAMES):
            tp, fp, fn = class_tp[class_id], class_fp[class_id], class_fn[class_id]
            total_tp += tp; total_fp += fp; total_fn += fn
            per_class.append({"threshold": threshold, "class": name, "tp": tp, "fp": fp, "fn": fn,
                              "precision": round(tp / (tp + fp), 6) if tp + fp else 0.0,
                              "recall": round(tp / (tp + fn), 6) if tp + fn else 0.0})
        current = {row["class"]: row for row in per_class[-len(CLASS_NAMES):]}
        summary.append({"threshold": threshold, "tp": total_tp, "false_positives": total_fp, "false_negatives": total_fn,
                        "precision": round(total_tp / (total_tp + total_fp), 6) if total_tp + total_fp else 0.0,
                        "recall": round(total_tp / (total_tp + total_fn), 6) if total_tp + total_fn else 0.0,
                        "crazing_recall": current["crazing"]["recall"],
                        "rolled_in_scale_recall": current["rolled-in_scale"]["recall"]})

    for name, rows in (("threshold_summary.csv", summary), ("threshold_per_class.csv", per_class)):
        with (args.out / name).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader(); writer.writerows(rows)
    (args.out / "metadata.json").write_text(json.dumps({"model": str(Path(args.model).resolve()), "split": "val", "imgsz": args.imgsz, "match_iou": args.match_iou, "nms_iou": args.nms_iou, "thresholds": args.thresholds}, indent=2), encoding="utf-8")
    print(f"Wrote threshold sweep: {args.out}")


if __name__ == "__main__":
    main()
