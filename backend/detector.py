"""Wraps:
  1) trained NEU-DET steel-surface defect detector (`model/best.pt`)
  2) COCO YOLO11m product/object detector (`yolo11m.pt`)
  3) YOLOv8n-seg rust & corrosion detector (`model/rust_corrosion.pt`)

Includes image-quality warnings, WMS disposition mapping, and distinct
bounding-box / mask rendering.
"""

import base64
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

from config import (
    BLUR_LAPLACIAN_THRESHOLD,
    BRIGHTNESS_MAX,
    BRIGHTNESS_MIN,
    CONF_THRESHOLD,
    DEFAULT_MODE,
    IMG_SIZE,
    MODEL_PATH,
    NMS_IOU,
    OBJECT_CONF_THRESHOLD,
    OBJECT_IMG_SIZE,
    OBJECT_MODEL_PATH,
    RUST_CONF_THRESHOLD,
    RUST_IGNORED_CLASSES,
    RUST_IMG_SIZE,
    RUST_MODEL_PATH,
    SUPPORTED_MODES,
)

SEVERITY_ORDER = ["MINOR", "MAJOR", "CRITICAL"]
CRITICAL_CONFIDENCE = 85.0
CRITICAL_AREA_RATIO = 0.08
MAJOR_CONFIDENCE = 60.0
MAJOR_AREA_RATIO = 0.05

# BGR colors matching the dark industrial UI theme
COLOR_OBJECT = (255, 208, 63)    # cyan (#3fd0ff)
COLOR_MINOR = (255, 208, 63)     # cyan (#3fd0ff)
COLOR_MAJOR = (84, 180, 255)     # amber (#ffb454)
COLOR_CRITICAL = (92, 92, 255)   # red (#ff5c5c)


def classify_severity(confidence_pct: float, area_ratio: float, class_name: str = "") -> str:
    lower_name = class_name.lower()
    if "severe" in lower_name:
        return "CRITICAL"
    if "moderate" in lower_name:
        return "MAJOR"
    if "mild" in lower_name:
        return "MINOR"
    if confidence_pct >= CRITICAL_CONFIDENCE and area_ratio >= CRITICAL_AREA_RATIO:
        return "CRITICAL"
    if confidence_pct >= MAJOR_CONFIDENCE or area_ratio >= MAJOR_AREA_RATIO:
        return "MAJOR"
    return "MINOR"


def map_wms_disposition(status: str, severity: str | None, mode: str, objects_found: int = 0) -> str:
    """Maps inspection outcome and severity to a WMS-ready action code."""
    if mode == "objects":
        return "IDENTIFIED" if objects_found > 0 else "NO_OBJECT"
    if mode == "combined" and objects_found == 0:
        return "NO_OBJECT"
    if status == "PASS":
        return "ACCEPT"
    if severity == "CRITICAL":
        return "RETURN_TO_VENDOR"
    if severity == "MAJOR":
        return "QUARANTINE"
    return "ACCEPT_WITH_NOTE"


def assess_image_quality(image_bgr: np.ndarray) -> dict:
    """Lightweight blur and exposure check to warn operators before trusting a frame."""
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    brightness = float(gray.mean())

    warnings: list[str] = []
    if blur_score < BLUR_LAPLACIAN_THRESHOLD:
        warnings.append("Image may be blurry — hold camera steady")
    if brightness < BRIGHTNESS_MIN:
        warnings.append("Image is too dark — improve lighting")
    elif brightness > BRIGHTNESS_MAX:
        warnings.append("Image is overexposed — reduce glare")

    return {
        "ok": len(warnings) == 0,
        "blur_score": round(blur_score, 1),
        "brightness": round(brightness, 1),
        "warnings": warnings,
    }


def _draw_box(
    canvas: np.ndarray,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    label: str,
    color: tuple[int, int, int],
    thickness: int = 2,
) -> None:
    h, w = canvas.shape[:2]
    px1 = max(0, min(w - 1, int(round(x1))))
    py1 = max(0, min(h - 1, int(round(y1))))
    px2 = max(0, min(w - 1, int(round(x2))))
    py2 = max(0, min(h - 1, int(round(y2))))

    cv2.rectangle(canvas, (px1, py1), (px2, py2), color, thickness)

    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = 0.5
    text_thickness = 1
    (tw, th), baseline = cv2.getTextSize(label, font, font_scale, text_thickness)
    pad = 4
    label_y1 = max(0, py1 - th - baseline - pad * 2)
    label_y2 = label_y1 + th + baseline + pad * 2
    label_x2 = min(w - 1, px1 + tw + pad * 2)

    cv2.rectangle(canvas, (px1, label_y1), (label_x2, label_y2), color, -1)
    cv2.putText(
        canvas,
        label,
        (px1 + pad, label_y2 - baseline - pad),
        font,
        font_scale,
        (12, 16, 20),
        text_thickness,
        cv2.LINE_AA,
    )


def _severity_color(severity: str) -> tuple[int, int, int]:
    if severity == "CRITICAL":
        return COLOR_CRITICAL
    if severity == "MAJOR":
        return COLOR_MAJOR
    return COLOR_MINOR


class DefectDetector:
    def __init__(self):
        if not MODEL_PATH.exists():
            raise FileNotFoundError(
                f"Defect model not found at {MODEL_PATH}. Run training/train.py first."
            )
        self.defect_model = YOLO(str(MODEL_PATH))
        self.class_names = self.defect_model.names  # {id: name}

        self.object_model = YOLO(str(OBJECT_MODEL_PATH)) if Path(OBJECT_MODEL_PATH).exists() else None
        self.object_model_name = Path(OBJECT_MODEL_PATH).name if self.object_model is not None else None
        self.object_class_names = self.object_model.names if self.object_model is not None else {}

        self.rust_model = YOLO(str(RUST_MODEL_PATH)) if Path(RUST_MODEL_PATH).exists() else None
        self.rust_class_names = self.rust_model.names if self.rust_model is not None else {}

    @property
    def object_model_loaded(self) -> bool:
        return self.object_model is not None

    @property
    def rust_model_loaded(self) -> bool:
        return self.rust_model is not None

    def _run_objects(self, image_bgr: np.ndarray, conf: float) -> list[dict]:
        if self.object_model is None:
            return []

        results = self.object_model.predict(
            source=image_bgr,
            imgsz=OBJECT_IMG_SIZE,
            conf=conf,
            iou=NMS_IOU,
            verbose=False,
        )
        objects = []
        for box in results[0].boxes:
            cls_id = int(box.cls[0])
            x1, y1, x2, y2 = [float(v) for v in box.xyxy[0]]
            confidence = round(float(box.conf[0]) * 100, 2)
            objects.append({
                "class_name": self.object_class_names[cls_id],
                "confidence": confidence,
                "bbox": {
                    "x1": round(x1, 1),
                    "y1": round(y1, 1),
                    "x2": round(x2, 1),
                    "y2": round(y2, 1),
                },
            })
        objects.sort(key=lambda o: o["confidence"], reverse=True)
        try:
            from app.services.tracker import product_tracker
            tracked = product_tracker.update(objects, image_bgr, save_snapshots=True, id_prefix="PRD")
            if tracked:
                return tracked
        except Exception:
            pass
        return objects

    def _run_rust(self, image_bgr: np.ndarray, conf: float, annotated: np.ndarray) -> list[dict]:
        if self.rust_model is None:
            return []

        img_h, img_w = image_bgr.shape[:2]
        full_area = float(img_w * img_h)

        results = self.rust_model.predict(
            source=image_bgr,
            imgsz=RUST_IMG_SIZE,
            conf=conf,
            iou=NMS_IOU,
            verbose=False,
        )
        res = results[0]
        defects = []
        overlay = annotated.copy()
        has_mask = False

        for idx, box in enumerate(res.boxes):
            cls_id = int(box.cls[0])
            raw_name = self.rust_class_names[cls_id]
            if raw_name.lower() in RUST_IGNORED_CLASSES:
                continue

            x1, y1, x2, y2 = [float(v) for v in box.xyxy[0]]
            confidence = round(float(box.conf[0]) * 100, 2)
            area_ratio = ((x2 - x1) * (y2 - y1)) / full_area if full_area > 0 else 0.0
            display_name = raw_name.lower()
            severity = classify_severity(confidence, area_ratio, display_name)
            color = _severity_color(severity)

            if res.masks is not None and idx < len(res.masks.xy):
                poly = res.masks.xy[idx]
                if len(poly) >= 3:
                    pts = np.round(poly).astype(np.int32).reshape((-1, 1, 2))
                    cv2.fillPoly(overlay, [pts], color)
                    has_mask = True

            defects.append({
                "class_name": display_name,
                "confidence": confidence,
                "severity": severity,
                "bbox": {
                    "x1": round(x1, 1),
                    "y1": round(y1, 1),
                    "x2": round(x2, 1),
                    "y2": round(y2, 1),
                },
            })

        if has_mask:
            cv2.addWeighted(overlay, 0.30, annotated, 0.70, 0, annotated)

        defects.sort(key=lambda d: d["confidence"], reverse=True)
        for d in defects:
            b = d["bbox"]
            _draw_box(
                annotated,
                b["x1"], b["y1"], b["x2"], b["y2"],
                f"{d['class_name']} {d['confidence']:.0f}%",
                _severity_color(d["severity"]),
            )
        return defects

    def _run_defects(
        self,
        image_bgr: np.ndarray,
        conf: float,
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        full_image_area: float | None = None,
        on_object: str | None = None,
    ) -> list[dict]:
        crop_h, crop_w = image_bgr.shape[:2]
        if crop_h < 8 or crop_w < 8:
            return []
        area_denom = full_image_area if full_image_area and full_image_area > 0 else float(crop_w * crop_h)

        results = self.defect_model.predict(
            source=image_bgr,
            imgsz=IMG_SIZE,
            conf=conf,
            iou=NMS_IOU,
            verbose=False,
        )
        defects = []
        for box in results[0].boxes:
            cls_id = int(box.cls[0])
            lx1, ly1, lx2, ly2 = [float(v) for v in box.xyxy[0]]
            confidence = round(float(box.conf[0]) * 100, 2)
            area_ratio = ((lx2 - lx1) * (ly2 - ly1)) / area_denom if area_denom > 0 else 0.0
            cls_name = self.class_names[cls_id]
            severity = classify_severity(confidence, area_ratio, cls_name)

            entry = {
                "class_name": cls_name,
                "confidence": confidence,
                "severity": severity,
                "bbox": {
                    "x1": round(lx1 + offset_x, 1),
                    "y1": round(ly1 + offset_y, 1),
                    "x2": round(lx2 + offset_x, 1),
                    "y2": round(ly2 + offset_y, 1),
                },
            }
            if on_object:
                entry["on_object"] = on_object
            defects.append(entry)

        defects.sort(key=lambda d: d["confidence"], reverse=True)
        return defects

    def predict(
        self,
        image_bgr: np.ndarray,
        mode: str = DEFAULT_MODE,
        conf: float | None = None,
        sku: str | None = None,
    ) -> dict:
        """Runs product, rust/corrosion, steel defect, or combined inspection."""
        mode = (mode or DEFAULT_MODE).strip().lower()
        if mode not in SUPPORTED_MODES:
            mode = DEFAULT_MODE

        if mode in ("objects", "combined") and self.object_model is None:
            mode = "defects"
        if mode == "rust" and self.rust_model is None:
            mode = "defects"

        defect_conf = CONF_THRESHOLD if conf is None else max(0.05, min(0.95, float(conf)))
        object_conf = OBJECT_CONF_THRESHOLD if conf is None else max(0.10, min(0.95, float(conf)))
        rust_conf = RUST_CONF_THRESHOLD if conf is None else max(0.05, min(0.95, float(conf)))

        img_h, img_w = image_bgr.shape[:2]
        full_area = float(img_w * img_h)
        quality = assess_image_quality(image_bgr)
        annotated = image_bgr.copy()

        objects: list[dict] = []
        defects: list[dict] = []
        note: str | None = None

        if mode == "objects":
            objects = self._run_objects(image_bgr, conf=object_conf)
            for obj in objects:
                b = obj["bbox"]
                _draw_box(
                    annotated,
                    b["x1"], b["y1"], b["x2"], b["y2"],
                    f"{obj['class_name']} {obj['confidence']:.0f}%",
                    COLOR_OBJECT,
                )
            status = "PASS" if len(objects) > 0 else "FAIL"
            note = (
                f"Detected {len(objects)} product(s) using {self.object_model_name}."
                if objects
                else "No known product detected in frame."
            )

        elif mode == "rust":
            defects = self._run_rust(image_bgr, conf=rust_conf, annotated=annotated)
            status = "FAIL" if len(defects) > 0 else "PASS"
            note = (
                f"Rust/corrosion detected ({len(defects)} region(s))."
                if defects
                else "No rust or corrosion detected."
            )

        elif mode == "combined":
            objects = self._run_objects(image_bgr, conf=object_conf)
            if objects:
                for obj in objects:
                    b = obj["bbox"]
                    x1 = max(0, int(np.floor(b["x1"])))
                    y1 = max(0, int(np.floor(b["y1"])))
                    x2 = min(img_w, int(np.ceil(b["x2"])))
                    y2 = min(img_h, int(np.ceil(b["y2"])))
                    crop = image_bgr[y1:y2, x1:x2]
                    _draw_box(
                        annotated,
                        b["x1"], b["y1"], b["x2"], b["y2"],
                        f"OBJ: {obj['class_name']} {obj['confidence']:.0f}%",
                        COLOR_OBJECT,
                    )
                    crop_defects = self._run_defects(
                        crop,
                        conf=defect_conf,
                        offset_x=float(x1),
                        offset_y=float(y1),
                        full_image_area=full_area,
                        on_object=obj["class_name"],
                    )
                    defects.extend(crop_defects)

                defects.sort(key=lambda d: d["confidence"], reverse=True)
                for d in defects:
                    b = d["bbox"]
                    _draw_box(
                        annotated,
                        b["x1"], b["y1"], b["x2"], b["y2"],
                        f"{d['class_name']} {d['confidence']:.0f}%",
                        _severity_color(d["severity"]),
                    )
                status = "FAIL" if len(defects) > 0 else "PASS"
                note = f"Product-first scan ({self.object_model_name} + NEU-DET)."
            else:
                status = "PASS"
                note = "No product detected — background skipped. Use Rust / Metal or Steel Defect mode for close-up surfaces."

        else:  # mode == "defects"
            defects = self._run_defects(image_bgr, conf=defect_conf, full_image_area=full_area)
            for d in defects:
                b = d["bbox"]
                _draw_box(
                    annotated,
                    b["x1"], b["y1"], b["x2"], b["y2"],
                    f"{d['class_name']} {d['confidence']:.0f}%",
                    _severity_color(d["severity"]),
                )
            status = "FAIL" if len(defects) > 0 else "PASS"
            note = "NEU-DET steel surface inspection active."

        overall_severity = None
        if defects:
            overall_severity = max(defects, key=lambda d: SEVERITY_ORDER.index(d["severity"]))["severity"]

        disposition = map_wms_disposition(status, overall_severity, mode, objects_found=len(objects))
        primary_object = objects[0]["class_name"] if objects else None

        active_conf = object_conf if mode == "objects" else rust_conf if mode == "rust" else defect_conf

        return {
            "status": status,
            "mode": mode,
            "sku": sku.strip() if sku and sku.strip() else None,
            "disposition": disposition,
            "confidence_threshold": round(active_conf, 2),
            "objects_found": len(objects),
            "primary_object": primary_object,
            "objects": objects,
            "defects_found": len(defects),
            "severity": overall_severity,
            "defects": defects,
            "quality": quality,
            "note": note,
            "annotated_image": self._encode_image_base64(annotated),
        }

    @staticmethod
    def _encode_image_base64(image_bgr: np.ndarray) -> str:
        success, buffer = cv2.imencode(".jpg", image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        if not success:
            raise RuntimeError("Failed to encode annotated image to JPEG")
        return base64.b64encode(buffer).decode("utf-8")


# Loaded once at import time so every request reuses the in-memory models.
detector = DefectDetector()
