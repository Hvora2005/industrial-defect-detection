"""Create visual and CSV evidence for missed and unreliable defect detections.

Run only against a frozen checkpoint. The script reads validation data and
writes reports; it never changes labels, images, or model weights.
"""

import argparse
import csv
from collections import Counter
from pathlib import Path

import cv2
from ultralytics import YOLO

from evaluate_detector import CLASS_NAMES, DATASET_ROOT, iou_xyxy, read_ground_truth


def parse_args():
    parser = argparse.ArgumentParser(description="Analyse difficult validation detections")
    parser.add_argument("--model", required=True)
    parser.add_argument("--imgsz", type=int, required=True)
    parser.add_argument("--operating-conf", type=float, default=.25)
    parser.add_argument("--match-iou", type=float, default=.50)
    parser.add_argument("--nms-iou", type=float, default=.70)
    parser.add_argument("--high-fp-conf", type=float, default=.70)
    parser.add_argument("--max-images-per-category", type=int, default=40)
    parser.add_argument("--out", type=Path, required=True)
    return parser.parse_args()


def draw(image, truths, predictions, title):
    canvas = image.copy()
    for truth in truths:
        x1, y1, x2, y2 = map(int, truth["box"])
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (255, 170, 0), 1)
        cv2.putText(canvas, f"GT {CLASS_NAMES[truth['class_id']]}", (x1, max(12, y1 - 3)), cv2.FONT_HERSHEY_SIMPLEX, .36, (255, 170, 0), 1)
    for prediction in predictions:
        x1, y1, x2, y2 = map(int, prediction["box"])
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (0, 0, 255), 1)
        cv2.putText(canvas, f"P {CLASS_NAMES[prediction['class_id']]} {prediction['confidence']:.2f}", (x1, min(canvas.shape[0] - 3, y2 + 10)), cv2.FONT_HERSHEY_SIMPLEX, .34, (0, 0, 255), 1)
    cv2.putText(canvas, title, (4, 14), cv2.FONT_HERSHEY_SIMPLEX, .42, (255, 255, 255), 1)
    return canvas


def main():
    args = parse_args()
    if args.out.exists(): raise SystemExit(f"Refusing to overwrite existing report directory: {args.out}")
    args.out.mkdir(parents=True)
    model = YOLO(args.model)
    rows, saved = [], {}
    for image_path in sorted((DATASET_ROOT / "images" / "val").glob("*")):
        image = cv2.imread(str(image_path)); height, width = image.shape[:2]
        label_path = DATASET_ROOT / "labels" / "val" / f"{image_path.stem}.txt"
        raw_lines = [line.strip() for line in label_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        truths = read_ground_truth(label_path, width, height)
        result = model.predict(image, imgsz=args.imgsz, conf=.001, iou=args.nms_iou, verbose=False)[0]
        predictions = [{"class_id": int(b.cls[0]), "confidence": float(b.conf[0]), "box": [float(v) for v in b.xyxy[0]]} for b in result.boxes]
        # Match by class at permissive confidence. A matched low-confidence box
        # becomes an actionable "below operating threshold" miss.
        candidates = sorted(((iou_xyxy(t["box"], p["box"]), ti, pi) for ti, t in enumerate(truths) for pi, p in enumerate(predictions) if t["class_id"] == p["class_id"]), reverse=True)
        used_truth, used_prediction = set(), set()
        events = []
        for overlap, ti, pi in candidates:
            if overlap < args.match_iou or ti in used_truth or pi in used_prediction: continue
            used_truth.add(ti); used_prediction.add(pi)
            if predictions[pi]["confidence"] < args.operating_conf:
                events.append(("low_confidence_correct", ti, pi, overlap))
        for ti, truth in enumerate(truths):
            if ti not in used_truth:
                events.append(("missed_detection", ti, None, None))
        for pi, prediction in enumerate(predictions):
            if pi not in used_prediction and prediction["confidence"] >= args.high_fp_conf:
                events.append(("high_confidence_false_positive", None, pi, None))
        for line, count in Counter(raw_lines).items():
            if count > 1:
                events.append(("potential_duplicate_annotation", None, None, None, int(line.split()[0])))
        for event in events:
            category, ti, pi, overlap = event[:4]
            class_id = event[4] if len(event) == 5 else (truths[ti]["class_id"] if ti is not None else predictions[pi]["class_id"])
            if category == "missed_detection" and class_id not in (0, 4):
                continue  # focus visual review on the requested weak classes
            brightness = round(float(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).mean()), 3)
            contrast = round(float(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).std()), 3)
            rows.append({"image": image_path.name, "category": category, "class": CLASS_NAMES[class_id],
                         "confidence": "" if pi is None else round(predictions[pi]["confidence"], 6),
                         "iou": "" if overlap is None else round(overlap, 6), "mean_brightness": brightness, "contrast_std": contrast})
            saved.setdefault(category, 0)
            if saved[category] < args.max_images_per_category:
                target = args.out / "images" / category; target.mkdir(parents=True, exist_ok=True)
                cv2.imwrite(str(target / image_path.name), draw(image, truths, predictions, category))
                saved[category] += 1
    with (args.out / "difficult_examples.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image", "category", "class", "confidence", "iou", "mean_brightness", "contrast_std"])
        writer.writeheader(); writer.writerows(rows)
    (args.out / "README.md").write_text(
        "# Difficult-example report\n\nBlue boxes are ground truth; red boxes are predictions generated at confidence 0.001. "
        "`missed_detection` means no same-class IoU match at the stated IoU. `low_confidence_correct` means a valid "
        "same-class match falls below the operating threshold. This is evidence for review, not an annotation correction.\n",
        encoding="utf-8")
    print(f"Wrote {len(rows)} evidence rows to {args.out}")


if __name__ == "__main__":
    main()
