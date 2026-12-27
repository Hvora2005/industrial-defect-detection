"""Evaluate a YOLO detector without changing dataset files.

The standard Ultralytics plots are useful summaries, but this tool records the
individual false positives, false negatives, low-confidence matches, and a
ground-truth-vs-prediction confusion matrix.  Use ``--split val`` for model
selection; reserve ``--split test`` for one final, frozen-model report.
"""

import argparse
import csv
import json
import time
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_ROOT = PROJECT_ROOT / "dataset"
CLASS_NAMES = [
    "crazing", "inclusion", "patches", "pitted_surface", "rolled-in_scale", "scratches"
]


def parse_args():
    parser = argparse.ArgumentParser(description="Create reproducible YOLO error-analysis reports")
    parser.add_argument("--model", default=str(PROJECT_ROOT / "model" / "best.pt"))
    parser.add_argument("--split", choices=("val", "test"), default="val")
    parser.add_argument("--imgsz", type=int, default=256)
    parser.add_argument("--conf", type=float, default=0.25,
                        help="Operating confidence threshold for FP/FN analysis")
    parser.add_argument("--iou", type=float, default=0.50,
                        help="IoU threshold used to match prediction and ground truth")
    parser.add_argument("--nms-iou", type=float, default=0.70)
    parser.add_argument("--save-failures", action="store_true",
                        help="Save annotated images for images that contain any FP or FN")
    parser.add_argument("--out", default=None,
                        help="Report directory (default: training/reports/<model>_<split>)")
    return parser.parse_args()


def iou_xyxy(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if not intersection:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return intersection / max(area_a + area_b - intersection, 1e-9)


def read_ground_truth(label_path, width, height):
    boxes = []
    for line in label_path.read_text(encoding="utf-8").splitlines():
        class_id, xc, yc, w, h = map(float, line.split())
        xc, yc, w, h = xc * width, yc * height, w * width, h * height
        boxes.append({"class_id": int(class_id), "box": [xc - w / 2, yc - h / 2, xc + w / 2, yc + h / 2]})
    return boxes


def write_csv(path, rows, fieldnames):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main():
    args = parse_args()
    model = YOLO(args.model)
    out_dir = Path(args.out) if args.out else PROJECT_ROOT / "training" / "reports" / f"{Path(args.model).stem}_{args.split}"
    out_dir.mkdir(parents=True, exist_ok=True)
    failures_dir = out_dir / "failure_images"
    if args.save_failures:
        failures_dir.mkdir(exist_ok=True)

    image_paths = sorted((DATASET_ROOT / "images" / args.split).glob("*"))
    if not image_paths:
        raise SystemExit(f"No images found in {DATASET_ROOT / 'images' / args.split}")

    # Rows are actual class; columns are predicted class. The final index is background.
    background = len(CLASS_NAMES)
    confusion = np.zeros((background + 1, background + 1), dtype=int)
    false_positives, false_negatives, matches = [], [], []
    class_tp = Counter()
    class_fp = Counter()
    class_fn = Counter()
    start = time.perf_counter()

    for image_path in image_paths:
        image = cv2.imread(str(image_path))
        if image is None:
            raise RuntimeError(f"Could not read {image_path}")
        height, width = image.shape[:2]
        truths = read_ground_truth(DATASET_ROOT / "labels" / args.split / f"{image_path.stem}.txt", width, height)
        result = model.predict(image, imgsz=args.imgsz, conf=args.conf, iou=args.nms_iou, verbose=False)[0]
        predictions = [
            {"class_id": int(box.cls[0]), "confidence": float(box.conf[0]), "box": [float(v) for v in box.xyxy[0]]}
            for box in result.boxes
        ]

        # Match without a class constraint first. This retains wrong-class matches in
        # the confusion matrix instead of reporting them as unrelated FP+FN pairs.
        candidates = sorted(
            ((iou_xyxy(truth["box"], prediction["box"]), ti, pi)
             for ti, truth in enumerate(truths) for pi, prediction in enumerate(predictions)),
            reverse=True,
        )
        matched_truths, matched_predictions = set(), set()
        image_errors = []
        for overlap, ti, pi in candidates:
            if overlap < args.iou or ti in matched_truths or pi in matched_predictions:
                continue
            matched_truths.add(ti)
            matched_predictions.add(pi)
            actual, predicted = truths[ti]["class_id"], predictions[pi]["class_id"]
            confusion[actual, predicted] += 1
            row = {
                "image": image_path.name, "actual_class": CLASS_NAMES[actual],
                "predicted_class": CLASS_NAMES[predicted], "confidence": round(predictions[pi]["confidence"], 6),
                "iou": round(overlap, 6), "status": "tp" if actual == predicted else "class_confusion",
            }
            matches.append(row)
            if actual == predicted:
                class_tp[actual] += 1
            else:
                class_fp[predicted] += 1
                class_fn[actual] += 1
                image_errors.append(row)

        for ti, truth in enumerate(truths):
            if ti in matched_truths:
                continue
            actual = truth["class_id"]
            confusion[actual, background] += 1
            class_fn[actual] += 1
            row = {"image": image_path.name, "actual_class": CLASS_NAMES[actual], "predicted_class": "background",
                   "confidence": "", "iou": "", "status": "false_negative"}
            false_negatives.append(row)
            image_errors.append(row)

        for pi, prediction in enumerate(predictions):
            if pi in matched_predictions:
                continue
            predicted = prediction["class_id"]
            confusion[background, predicted] += 1
            class_fp[predicted] += 1
            row = {"image": image_path.name, "actual_class": "background", "predicted_class": CLASS_NAMES[predicted],
                   "confidence": round(prediction["confidence"], 6), "iou": "", "status": "false_positive"}
            false_positives.append(row)
            image_errors.append(row)

        if args.save_failures and image_errors:
            cv2.imwrite(str(failures_dir / image_path.name), result.plot())

    elapsed = time.perf_counter() - start
    per_class = []
    for class_id, class_name in enumerate(CLASS_NAMES):
        tp, fp, fn = class_tp[class_id], class_fp[class_id], class_fn[class_id]
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        per_class.append({"class": class_name, "tp": tp, "fp": fp, "fn": fn,
                          "precision_at_operating_point": round(precision, 6),
                          "recall_at_operating_point": round(recall, 6)})

    write_csv(out_dir / "per_class_operating_metrics.csv", per_class, list(per_class[0]))
    write_csv(out_dir / "matches.csv", matches, ["image", "actual_class", "predicted_class", "confidence", "iou", "status"])
    write_csv(out_dir / "false_positives.csv", false_positives, ["image", "actual_class", "predicted_class", "confidence", "iou", "status"])
    write_csv(out_dir / "false_negatives.csv", false_negatives, ["image", "actual_class", "predicted_class", "confidence", "iou", "status"])
    with (out_dir / "confusion_matrix.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["actual\\predicted", *CLASS_NAMES, "background"])
        for index, row in enumerate(confusion):
            writer.writerow([CLASS_NAMES[index] if index < background else "background", *row.tolist()])

    summary = {
        "model": str(Path(args.model).resolve()), "split": args.split, "images": len(image_paths),
        "imgsz": args.imgsz, "confidence_threshold": args.conf, "match_iou_threshold": args.iou,
        "nms_iou_threshold": args.nms_iou, "false_positives": len(false_positives),
        "false_negatives": len(false_negatives), "class_confusions": sum(1 for row in matches if row["status"] == "class_confusion"),
        "elapsed_seconds": round(elapsed, 3), "images_per_second_end_to_end": round(len(image_paths) / elapsed, 3),
        "per_class": per_class,
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Reports written to: {out_dir}")


if __name__ == "__main__":
    main()
