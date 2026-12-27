"""Enterprise QMS platform business logic & repositories.

Provides Clean Architecture services decoupled from HTTP routes for:
- Multi-factory, multi-line, multi-camera hierarchy & health monitoring
- Audit logging
- Alerts & AI maintenance recommendations
- Shift analytics (Morning / Evening / Night)
- Product & Steel recording linked to live detections
- Manual review queue gating & supervisor decisions
"""

import csv
import datetime
import io
import json
import uuid
from typing import Optional

from app.domain.enums import AlertSeverity, CameraStatus, ShiftName
from app.infrastructure.models import (
    Alert,
    AuditLog,
    Batch,
    Camera,
    Factory,
    Product,
    ProductEvent,
    ProductionLine,
    ReviewQueueItem,
    SessionLocal,
    SteelProduct,
    WarehouseMovement,
    utcnow,
)

# Configurable thresholds for automated alerts & manual review gating
REVIEW_CONFIDENCE_THRESHOLD = 55.0
DEFECT_RATE_ALERT_THRESHOLD = 25.0
LOW_INVENTORY_READY_LIMIT = 10


def seed_default_hierarchy() -> None:
    """Seeds one default Factory -> Line -> Camera so the platform works out of the box."""
    session = SessionLocal()
    try:
        factory = session.query(Factory).filter_by(code="FAC-01").first()
        if not factory:
            factory = Factory(code="FAC-01", name="Primary Manufacturing Plant", location="Zone A")
            session.add(factory)
            session.flush()

        line = session.query(ProductionLine).filter_by(code="LINE-01").first()
        if not line:
            line = ProductionLine(code="LINE-01", name="Inspection Line 01", factory_id=factory.id)
            session.add(line)
            session.flush()

        cam = session.query(Camera).filter_by(camera_code="CAM-LINE-01").first()
        if not cam:
            session.add(
                Camera(
                    camera_code="CAM-LINE-01",
                    name="Mobile Inspection Camera",
                    line_id=line.id,
                    status=CameraStatus.ONLINE.value,
                    fps=0.5,
                    latency_ms=180.0,
                    last_heartbeat=utcnow(),
                )
            )
        session.commit()
    finally:
        session.close()


def log_audit(
    actor: str,
    role: str,
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> None:
    session = SessionLocal()
    try:
        session.add(
            AuditLog(
                actor=actor,
                role=role,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                metadata_json=json.dumps(metadata or {}),
            )
        )
        session.commit()
    finally:
        session.close()


def create_alert(alert_type: str, severity: str, message: str, source: Optional[str] = None) -> None:
    session = SessionLocal()
    try:
        # Deduplicate unacknowledged identical alerts to avoid noise
        exists = (
            session.query(Alert)
            .filter_by(alert_type=alert_type, source=source, acknowledged=False)
            .first()
        )
        if not exists:
            session.add(
                Alert(alert_type=alert_type, severity=severity, message=message, source=source)
            )
            session.commit()
    finally:
        session.close()


def classify_shift(dt: datetime.datetime) -> str:
    hour = dt.hour
    if 6 <= hour < 14:
        return ShiftName.MORNING.value
    if 14 <= hour < 22:
        return ShiftName.EVENING.value
    return ShiftName.NIGHT.value


def record_inspection_artifacts(result: dict, elapsed_ms: float = 0.0, camera_code: str = "CAM-LINE-01") -> dict:
    """Links live `/detect` and `/upload` outputs into enterprise QMS tables.

    Non-blocking design: callers wrap or tolerate cleanly so legacy inference
    responses remain backward-compatible.
    """
    session = SessionLocal()
    created_product_ids: list[str] = []
    queued_for_review = False

    try:
        active_batch = (
            session.query(Batch).filter_by(status="ACTIVE").order_by(Batch.id.desc()).first()
        )
        batch_id = active_batch.id if active_batch else None
        status = "PASSED" if result.get("status") == "PASS" else "FAILED"
        defects = result.get("defects", [])
        objects = result.get("objects", [])
        top_defect = defects[0] if defects else None
        top_conf = top_defect["confidence"] if top_defect else (objects[0]["confidence"] if objects else 100.0)

        # Update camera heartbeat & latency automatically
        cam = session.query(Camera).filter_by(camera_code=camera_code).first()
        if cam:
            cam.last_heartbeat = utcnow()
            cam.latency_ms = round(elapsed_ms, 1)
            cam.status = CameraStatus.ONLINE.value
            if elapsed_ms > 0:
                cam.fps = round(min(60.0, 1000.0 / max(1.0, elapsed_ms)), 2)

        # Record tracked products detected in this frame
        for obj in objects:
            pid = obj.get("product_id") or f"PRD-{uuid.uuid4().hex[:8].upper()}"
            existing = session.query(Product).filter_by(product_id=pid).first()
            if not existing:
                prod = Product(
                    product_id=pid,
                    track_id=obj.get("track_id"),
                    category=obj.get("category", "general"),
                    label=obj.get("class_name", "product"),
                    batch_id=batch_id,
                    camera_code=camera_code,
                    confidence=obj.get("confidence", 0.0),
                    width_px=obj.get("width_px", 0.0),
                    height_px=obj.get("height_px", 0.0),
                    orientation_deg=obj.get("orientation_deg", 0.0),
                    in_roi=obj.get("in_roi", True),
                    inspection_duration_ms=round(elapsed_ms, 1),
                    bbox_json=json.dumps(obj.get("bbox", {})),
                    inspection_status="MANUAL_REVIEW" if top_conf < REVIEW_CONFIDENCE_THRESHOLD else status,
                    warehouse_state="HOLD" if status == "FAILED" else "READY_FOR_DISPATCH",
                    barcode=result.get("sku"),
                    image_path=obj.get("snapshot_path"),
                )
                session.add(prod)
                created_product_ids.append(pid)
            else:
                existing.inspection_status = status
                existing.inspection_duration_ms = round(elapsed_ms, 1)
                created_product_ids.append(pid)

            session.add(
                ProductEvent(
                    product_id=pid,
                    event_type="INSPECTION",
                    status=status,
                    severity=result.get("severity"),
                    confidence=top_conf,
                    details_json=json.dumps({"mode": result.get("mode"), "defects_found": len(defects)}),
                )
            )

        # Move low-confidence detections automatically into supervisor manual review queue
        if (defects or objects) and top_conf < REVIEW_CONFIDENCE_THRESHOLD:
            session.add(
                ReviewQueueItem(
                    inspection_ref=result.get("sku") or f"INSP-{uuid.uuid4().hex[:6].upper()}",
                    product_id=created_product_ids[0] if created_product_ids else None,
                    mode=result.get("mode", "combined"),
                    confidence=round(top_conf, 2),
                    threshold_used=REVIEW_CONFIDENCE_THRESHOLD,
                    primary_label=top_defect["class_name"] if top_defect else (objects[0]["class_name"] if objects else None),
                    severity=result.get("severity"),
                    status="PENDING",
                )
            )
            queued_for_review = True

        # Check camera quality warning -> recommendation/alert if severe blur
        quality = result.get("quality") or {}
        if quality and not quality.get("ok", True):
            warnings_str = " ".join(quality.get("warnings", []))
            if "blurry" in warnings_str.lower() or "dark" in warnings_str.lower():
                session.add(
                    Alert(
                        alert_type="CAMERA_QUALITY",
                        severity=AlertSeverity.INFO.value,
                        message=f"{camera_code}: {warnings_str}",
                        source=camera_code,
                    )
                )

        session.commit()
    finally:
        session.close()

    return {
        "product_ids": created_product_ids,
        "queued_for_review": queued_for_review,
    }


def build_recommendations(stats: dict, cameras: list[dict], quality_alerts: int = 0) -> list[dict]:
    """Rule-based actionable maintenance & QA recommendations from live metrics."""
    recs: list[dict] = []
    dist = stats.get("defect_distribution") or {}
    defect_rate = float(stats.get("defect_rate") or 0.0)

    if defect_rate >= DEFECT_RATE_ALERT_THRESHOLD:
        recs.append({
            "priority": "HIGH",
            "title": "Inspect production line & tooling",
            "detail": f"Overall defect rate is {defect_rate:.1f}% (above {DEFECT_RATE_ALERT_THRESHOLD:.0f}% target).",
            "action": "Audit active batch and verify upstream calibration.",
        })

    if dist.get("scratches", 0) >= 2:
        recs.append({
            "priority": "HIGH",
            "title": "Inspect Conveyor Belt & guide rails",
            "detail": f"{dist['scratches']} scratch defect(s) recorded — typical of abrasive contact points.",
            "action": "Check transfer rollers and belt alignment.",
        })

    if dist.get("rolled-in_scale", 0) >= 2 or dist.get("pitted_surface", 0) >= 2:
        recs.append({
            "priority": "MEDIUM",
            "title": "Inspect Roller & descaling stage",
            "detail": "Repeated scale/pitting patterns detected on steel surfaces.",
            "action": "Inspect roller surfaces and pressure settings.",
        })

    if dist.get("inclusion", 0) >= 2 or dist.get("crazing", 0) >= 2:
        recs.append({
            "priority": "MEDIUM",
            "title": "Check Machine 2 material feed",
            "detail": "Inclusions or crazing trends often originate in raw material prep or cooling.",
            "action": "Review batch lot supplier and furnace temperature logs.",
        })

    offline_cams = [c["camera_code"] for c in cameras if c.get("status") == "OFFLINE"]
    if offline_cams:
        recs.append({
            "priority": "HIGH",
            "title": "Restore offline camera(s)",
            "detail": f"Offline: {', '.join(offline_cams)}.",
            "action": "Check power, Wi-Fi link, and heartbeat service.",
        })

    if quality_alerts > 0:
        recs.append({
            "priority": "LOW",
            "title": "Clean Camera Lens & check lighting",
            "detail": f"{quality_alerts} recent blur/exposure warning(s) logged.",
            "action": "Wipe camera lens and stabilize dock illumination.",
        })

    if not recs:
        recs.append({
            "priority": "INFO",
            "title": "All systems operating within targets",
            "detail": "No recurring defect spikes, offline cameras, or lens warnings detected.",
            "action": "Continue scheduled inspections.",
        })

    return recs


def export_products_csv(rows: list[Product]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Product ID", "Category", "Label", "Batch ID", "Camera", "Confidence (%)", "Status", "Warehouse State", "Barcode", "Location", "Timestamp (UTC)"])
    for p in rows:
        w.writerow([
            p.product_id, p.category, p.label, p.batch_id or "", p.camera_code,
            round(p.confidence, 2), p.inspection_status, p.warehouse_state,
            p.barcode or "", p.location_code or "", p.timestamp.isoformat() + "Z",
        ])
    return buf.getvalue()


def export_steel_csv(rows: list[SteelProduct]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Steel ID", "Product ID", "Batch ID", "Steel Type", "Width (mm)", "Height (mm)", "Length (mm)", "Area (mm2)", "Confidence (%)", "Camera", "Line", "Status", "Timestamp (UTC)"])
    for s in rows:
        w.writerow([
            s.steel_id, s.product_id or "", s.batch_id or "", s.steel_type,
            s.width, s.height, s.length, s.surface_area, round(s.confidence, 2),
            s.camera, s.line_code or "", s.status, s.timestamp.isoformat() + "Z",
        ])
    return buf.getvalue()


def serialize_product(p: Product) -> dict:
    return {
        "product_id": p.product_id,
        "track_id": p.track_id,
        "category": p.category,
        "label": p.label,
        "batch_id": p.batch_id,
        "camera_code": p.camera_code,
        "line_code": p.line_code,
        "confidence": round(p.confidence, 2),
        "width_px": p.width_px,
        "height_px": p.height_px,
        "orientation_deg": p.orientation_deg,
        "in_roi": p.in_roi,
        "inspection_duration_ms": p.inspection_duration_ms,
        "inspection_status": p.inspection_status,
        "warehouse_state": p.warehouse_state,
        "barcode": p.barcode,
        "location_code": p.location_code,
        "image_path": p.image_path,
        "timestamp": p.timestamp.isoformat() + "Z",
    }


def serialize_steel(s: SteelProduct) -> dict:
    return {
        "steel_id": s.steel_id,
        "product_id": s.product_id,
        "batch_id": s.batch_id,
        "steel_type": s.steel_type,
        "width": s.width,
        "height": s.height,
        "length": s.length,
        "surface_area": s.surface_area,
        "orientation_deg": s.orientation_deg,
        "position": json.loads(s.position_json or "{}"),
        "bbox": json.loads(s.bbox_json or "{}"),
        "confidence": round(s.confidence, 2),
        "camera": s.camera,
        "line_code": s.line_code,
        "status": s.status,
        "image_path": s.image_path,
        "timestamp": s.timestamp.isoformat() + "Z",
    }
