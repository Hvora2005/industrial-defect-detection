"""Clean Architecture Product & Steel Tracking Service.

Handles:
- Cross-frame IoU + centroid multi-object tracking (prevents duplicate IDs)
- ROI inspection-zone filtering
- Partial-detection rejection for steel items
- Estimated dimensions (px + calibrated mm), surface area & orientation angle
- Modular steel-type classification interface (swap heuristic for custom model)
- Product & cropped steel snapshot persistence
"""

from dataclasses import dataclass, field
import datetime
import math
from pathlib import Path
import time
import uuid

import cv2
import numpy as np

from app.domain.enums import ProductCategory, SteelType

SNAPSHOT_DIR = Path(__file__).resolve().parents[3] / "outputs" / "snapshots"
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)

# Configurable pixel-to-millimeter scale (calibrate per camera station)
DEFAULT_PX_TO_MM = 0.45

# Mapping from COCO product labels to enterprise QMS categories
COCO_CATEGORY_MAP = {
    "bottle": ProductCategory.BOTTLES.value,
    "wine glass": ProductCategory.BOTTLES.value,
    "cup": ProductCategory.BOTTLES.value,
    "car": ProductCategory.AUTOMOTIVE_PARTS.value,
    "truck": ProductCategory.AUTOMOTIVE_PARTS.value,
    "bus": ProductCategory.AUTOMOTIVE_PARTS.value,
    "motorcycle": ProductCategory.AUTOMOTIVE_PARTS.value,
    "bicycle": ProductCategory.AUTOMOTIVE_PARTS.value,
    "cell phone": ProductCategory.PCB.value,
    "laptop": ProductCategory.PCB.value,
    "keyboard": ProductCategory.PCB.value,
    "mouse": ProductCategory.PCB.value,
    "remote": ProductCategory.PCB.value,
    "tv": ProductCategory.PCB.value,
    "book": ProductCategory.PACKAGING.value,
    "suitcase": ProductCategory.PACKAGING.value,
    "handbag": ProductCategory.PACKAGING.value,
    "backpack": ProductCategory.PACKAGING.value,
}


def compute_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    denom = area_a + area_b - inter
    return inter / denom if denom > 0 else 0.0


def generate_product_id(prefix: str = "PRD") -> str:
    day = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
    token = uuid.uuid4().hex[:6].upper()
    return f"{prefix}-{day}-{token}"


def estimate_orientation(crop_bgr: np.ndarray) -> float:
    """Estimates dominant product angle in degrees using minAreaRect."""
    if crop_bgr is None or crop_bgr.size == 0 or min(crop_bgr.shape[:2]) < 12:
        return 0.0
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 40, 120)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return 0.0
    largest = max(contours, key=cv2.contourArea)
    if cv2.contourArea(largest) < 25:
        return 0.0
    _, _, angle = cv2.minAreaRect(largest)
    return round(float(angle), 1)


def classify_steel_type(crop_bgr: np.ndarray, width_px: float, height_px: float) -> str:
    """Modular geometric baseline classifier for industrial steel shapes.

    Swap this function for a trained steel-type YOLO/CNN model without changing
    the tracker, database, or API contracts.
    """
    if width_px <= 0 or height_px <= 0:
        return SteelType.PLATE.value

    aspect = max(width_px, height_px) / max(1.0, min(width_px, height_px))
    # Estimate circularity from edges to identify coils / pipes
    circularity = 0.0
    if crop_bgr is not None and crop_bgr.size > 0 and min(crop_bgr.shape[:2]) >= 16:
        gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if contours:
            c = max(contours, key=cv2.contourArea)
            perim = cv2.arcLength(c, True)
            area = cv2.contourArea(c)
            if perim > 0:
                circularity = (4.0 * math.pi * area) / (perim * perim)

    if aspect <= 1.25 and circularity >= 0.55:
        return SteelType.COIL.value
    if aspect >= 4.2:
        return SteelType.ROD.value if min(width_px, height_px) < 90 else SteelType.PIPE.value
    if aspect >= 2.4:
        return SteelType.BAR.value
    if aspect >= 1.55:
        return SteelType.BILLET.value if min(width_px, height_px) >= 120 else SteelType.SHEET.value
    return SteelType.PLATE.value


def is_partial_detection(
    bbox: tuple[float, float, float, float],
    img_w: int,
    img_h: int,
    margin_px: int = 4,
    min_area_ratio: float = 0.015,
) -> bool:
    """Rejects tiny noise boxes or boxes strongly clipped against frame borders."""
    x1, y1, x2, y2 = bbox
    box_area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    img_area = float(max(1, img_w * img_h))
    if (box_area / img_area) < min_area_ratio:
        return True
    clipped_edges = sum([
        x1 <= margin_px,
        y1 <= margin_px,
        x2 >= img_w - margin_px,
        y2 >= img_h - margin_px,
    ])
    return clipped_edges >= 3


@dataclass
class TrackState:
    track_id: int
    product_id: str
    label: str
    bbox: tuple[float, float, float, float]
    missed_frames: int = 0
    last_seen: float = field(default_factory=time.time)


class ProductTracker:
    """Lightweight IoU + centroid tracker to avoid duplicate product IDs across frames."""

    def __init__(self, iou_threshold: float = 0.30, max_missed: int = 12):
        self.iou_threshold = iou_threshold
        self.max_missed = max_missed
        self._next_track_id = 1
        self._tracks: dict[int, TrackState] = {}

    def reset(self) -> None:
        self._tracks.clear()
        self._next_track_id = 1

    def update(
        self,
        detections: list[dict],
        image_bgr: np.ndarray,
        roi: tuple[float, float, float, float] = (0.02, 0.02, 0.98, 0.98),
        save_snapshots: bool = True,
        id_prefix: str = "PRD",
        px_to_mm: float = DEFAULT_PX_TO_MM,
    ) -> list[dict]:
        img_h, img_w = image_bgr.shape[:2]
        rx1, ry1, rx2, ry2 = roi[0] * img_w, roi[1] * img_h, roi[2] * img_w, roi[3] * img_h

        for t in self._tracks.values():
            t.missed_frames += 1

        matched_track_ids: set[int] = set()
        enriched: list[dict] = []

        for det in detections:
            b = det["bbox"]
            box = (float(b["x1"]), float(b["y1"]), float(b["x2"]), float(b["y2"]))
            cx = (box[0] + box[2]) / 2.0
            cy = (box[1] + box[3]) / 2.0
            in_roi = rx1 <= cx <= rx2 and ry1 <= cy <= ry2
            if not in_roi:
                continue

            label = det.get("class_name", "product")
            best_tid = None
            best_score = self.iou_threshold

            for tid, state in self._tracks.items():
                if tid in matched_track_ids or state.label != label:
                    continue
                score = compute_iou(box, state.bbox)
                if score > best_score:
                    best_score = score
                    best_tid = tid

            if best_tid is not None:
                state = self._tracks[best_tid]
                state.bbox = box
                state.missed_frames = 0
                state.last_seen = time.time()
                is_new = False
            else:
                tid = self._next_track_id
                self._next_track_id += 1
                state = TrackState(
                    track_id=tid,
                    product_id=generate_product_id(id_prefix),
                    label=label,
                    bbox=box,
                )
                self._tracks[tid] = state
                best_tid = tid
                is_new = True

            matched_track_ids.add(best_tid)

            x1 = max(0, int(round(box[0])))
            y1 = max(0, int(round(box[1])))
            x2 = min(img_w, int(round(box[2])))
            y2 = min(img_h, int(round(box[3])))
            crop = image_bgr[y1:y2, x1:x2]
            width_px = max(0.0, box[2] - box[0])
            height_px = max(0.0, box[3] - box[1])
            orientation = estimate_orientation(crop)

            snap_rel = None
            if save_snapshots and is_new and crop.size > 0:
                filename = f"{state.product_id}.jpg"
                cv2.imwrite(str(SNAPSHOT_DIR / filename), crop)
                snap_rel = f"outputs/snapshots/{filename}"

            enriched.append({
                **det,
                "track_id": state.track_id,
                "product_id": state.product_id,
                "is_new_track": is_new,
                "category": COCO_CATEGORY_MAP.get(label.lower(), ProductCategory.GENERAL.value),
                "in_roi": True,
                "width_px": round(width_px, 1),
                "height_px": round(height_px, 1),
                "width_mm": round(width_px * px_to_mm, 1),
                "height_mm": round(height_px * px_to_mm, 1),
                "surface_area_mm2": round((width_px * px_to_mm) * (height_px * px_to_mm), 1),
                "orientation_deg": orientation,
                "snapshot_path": snap_rel,
            })

        stale = [tid for tid, s in self._tracks.items() if s.missed_frames > self.max_missed]
        for tid in stale:
            del self._tracks[tid]

        return enriched


# Singleton tracker reused across live frames; resettable per station/camera
product_tracker = ProductTracker()
steel_tracker = ProductTracker(iou_threshold=0.28, max_missed=10)
