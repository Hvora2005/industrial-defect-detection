"""Versioned Enterprise REST API (`/api/v1`) for OptiQC QMS & WMS Platform.

Covers all 17 platform modules plus Product Tracking & Steel Detection APIs:
- Auth & RBAC (Admin / Supervisor / Operator)
- Products, Tracking, History, Delete & CSV Export
- Steel Detection, History, Analytics, Search & CSV Export
- Batch Management, Assignments, Stats, Completion & Report Export
- Manual Review Queue & Supervisor Decisions
- Audit Logs
- Shift Analytics (Morning / Evening / Night) & Daily/Weekly/Monthly Production
- Camera Health, Multi-Camera, Multi-Line & Multi-Factory Hierarchy
- AI Recommendations & Alerts/Notifications
- Warehouse Management (Barcode/QR, Locations, Movements, Dispatch/Hold/Reject)
- ERP / WMS Integration Event Feed
"""

import csv
import datetime
import io
import json
import uuid
from typing import Optional

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse

from app.domain.enums import (
    AlertSeverity,
    CameraStatus,
    ProductCategory,
    SteelType,
    UserRole,
)
from app.domain.schemas import (
    BatchAssignRequest,
    BatchCreate,
    CameraCreate,
    CameraHeartbeat,
    FactoryCreate,
    LineCreate,
    LoginRequest,
    ProductCreate,
    ProductUpdate,
    ReviewDecisionRequest,
    SteelProductCreate,
    UserCreateRequest,
    WarehouseMovementCreate,
)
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
    User,
    WarehouseMovement,
    utcnow,
)
from app.services.auth import (
    create_access_token,
    get_optional_user,
    hash_password,
    require_roles,
    verify_password,
)
from app.services.platform import (
    LOW_INVENTORY_READY_LIMIT,
    build_recommendations,
    classify_shift,
    create_alert,
    export_products_csv,
    export_steel_csv,
    log_audit,
    serialize_product,
    serialize_steel,
)
from app.services.tracker import (
    classify_steel_type,
    generate_product_id,
    is_partial_detection,
    product_tracker,
    steel_tracker,
)
from database import Inspection, get_stats

router = APIRouter(prefix="/api/v1", tags=["Enterprise QMS v1"])


# ---------------------------------------------------------------------------
# Categories & Auth / RBAC
# ---------------------------------------------------------------------------

@router.get("/categories")
def list_categories():
    return {
        "product_categories": [c.value for c in ProductCategory],
        "steel_types": [s.value for s in SteelType],
    }


@router.post("/auth/login")
def login(payload: LoginRequest):
    session = SessionLocal()
    try:
        user = session.query(User).filter_by(username=payload.username, active=True).first()
        if not user or not verify_password(payload.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Invalid username or password.")
        token = create_access_token(user.username, user.role, user.full_name)
    finally:
        session.close()

    log_audit(payload.username, user.role, "LOGIN", "user", payload.username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"username": user.username, "full_name": user.full_name, "role": user.role},
    }


@router.get("/auth/me")
def get_me(user: dict = Depends(get_optional_user)):
    return {"user": user}


@router.get("/users")
def list_users(user: dict = Depends(require_roles(UserRole.ADMIN, UserRole.SUPERVISOR))):
    session = SessionLocal()
    try:
        rows = session.query(User).order_by(User.id.asc()).all()
        return {
            "users": [
                {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "active": u.active}
                for u in rows
            ]
        }
    finally:
        session.close()


@router.post("/users", status_code=201)
def create_user(payload: UserCreateRequest, actor: dict = Depends(require_roles(UserRole.ADMIN))):
    session = SessionLocal()
    try:
        if session.query(User).filter_by(username=payload.username).first():
            raise HTTPException(status_code=409, detail="Username already exists.")
        new_user = User(
            username=payload.username,
            full_name=payload.full_name,
            role=payload.role.value,
            password_hash=hash_password(payload.password),
        )
        session.add(new_user)
        session.commit()
        session.refresh(new_user)
    finally:
        session.close()

    log_audit(actor["username"], actor["role"], "USER_CREATED", "user", new_user.username, {"role": new_user.role})
    return {"id": new_user.id, "username": new_user.username, "role": new_user.role}


# ---------------------------------------------------------------------------
# Multi-Factory, Multi-Line & Multi-Camera Hierarchy + Health
# ---------------------------------------------------------------------------

@router.get("/factories")
def list_factories():
    session = SessionLocal()
    try:
        rows = session.query(Factory).order_by(Factory.id.asc()).all()
        return {"factories": [{"id": f.id, "code": f.code, "name": f.name, "location": f.location, "active": f.active} for f in rows]}
    finally:
        session.close()


@router.post("/factories", status_code=201)
def create_factory(payload: FactoryCreate, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        if session.query(Factory).filter_by(code=payload.code).first():
            raise HTTPException(status_code=409, detail="Factory code already exists.")
        f = Factory(code=payload.code, name=payload.name, location=payload.location)
        session.add(f)
        session.commit()
        session.refresh(f)
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "FACTORY_CREATED", "factory", f.code)
    return {"id": f.id, "code": f.code, "name": f.name, "location": f.location}


@router.get("/lines")
def list_lines(factory_id: Optional[int] = None):
    session = SessionLocal()
    try:
        q = session.query(ProductionLine)
        if factory_id:
            q = q.filter_by(factory_id=factory_id)
        rows = q.order_by(ProductionLine.id.asc()).all()
        return {"lines": [{"id": l.id, "code": l.code, "name": l.name, "factory_id": l.factory_id, "active": l.active} for l in rows]}
    finally:
        session.close()


@router.post("/lines", status_code=201)
def create_line(payload: LineCreate, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        if not session.query(Factory).filter_by(id=payload.factory_id).first():
            raise HTTPException(status_code=404, detail="Factory not found.")
        if session.query(ProductionLine).filter_by(code=payload.code).first():
            raise HTTPException(status_code=409, detail="Line code already exists.")
        l = ProductionLine(code=payload.code, name=payload.name, factory_id=payload.factory_id)
        session.add(l)
        session.commit()
        session.refresh(l)
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "LINE_CREATED", "line", l.code)
    return {"id": l.id, "code": l.code, "name": l.name, "factory_id": l.factory_id}


@router.get("/cameras")
def list_cameras():
    session = SessionLocal()
    try:
        now = utcnow()
        rows = session.query(Camera).order_by(Camera.id.asc()).all()
        out = []
        for c in rows:
            age_s = (now - c.last_heartbeat).total_seconds() if c.last_heartbeat else 999999
            effective_status = c.status
            if age_s > 600 and c.status == CameraStatus.ONLINE.value:
                effective_status = CameraStatus.DEGRADED.value
            out.append({
                "id": c.id,
                "camera_code": c.camera_code,
                "name": c.name,
                "line_id": c.line_id,
                "stream_url": c.stream_url,
                "status": effective_status,
                "fps": c.fps,
                "latency_ms": c.latency_ms,
                "last_heartbeat": c.last_heartbeat.isoformat() + "Z" if c.last_heartbeat else None,
            })
        return {"cameras": out}
    finally:
        session.close()


@router.post("/cameras", status_code=201)
def create_camera(payload: CameraCreate, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        if not session.query(ProductionLine).filter_by(id=payload.line_id).first():
            raise HTTPException(status_code=404, detail="Production line not found.")
        if session.query(Camera).filter_by(camera_code=payload.camera_code).first():
            raise HTTPException(status_code=409, detail="Camera code already exists.")
        cam = Camera(
            camera_code=payload.camera_code,
            name=payload.name,
            line_id=payload.line_id,
            stream_url=payload.stream_url,
            status=CameraStatus.ONLINE.value,
        )
        session.add(cam)
        session.commit()
        session.refresh(cam)
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "CAMERA_CREATED", "camera", cam.camera_code)
    return {"id": cam.id, "camera_code": cam.camera_code, "name": cam.name, "status": cam.status}


@router.post("/cameras/{camera_code}/heartbeat")
def camera_heartbeat(camera_code: str, payload: CameraHeartbeat):
    session = SessionLocal()
    try:
        cam = session.query(Camera).filter_by(camera_code=camera_code).first()
        if not cam:
            raise HTTPException(status_code=404, detail="Camera not found.")
        cam.fps = payload.fps
        cam.latency_ms = payload.latency_ms
        cam.status = payload.status or (CameraStatus.OFFLINE.value if payload.fps == 0 else CameraStatus.ONLINE.value)
        cam.last_heartbeat = utcnow()
        session.commit()
        status_out = cam.status
    finally:
        session.close()

    if status_out == CameraStatus.OFFLINE.value:
        create_alert("CAMERA_OFFLINE", AlertSeverity.CRITICAL.value, f"Camera {camera_code} reported OFFLINE.", source=camera_code)
    return {"camera_code": camera_code, "status": status_out, "fps": payload.fps, "latency_ms": payload.latency_ms}


# ---------------------------------------------------------------------------
# Product Tracking & Lifecycle
# ---------------------------------------------------------------------------

@router.get("/products/stats")
def product_stats():
    session = SessionLocal()
    try:
        rows = session.query(Product).all()
        today = utcnow().date()
        return {
            "total_products": len(rows),
            "products_today": sum(1 for r in rows if r.timestamp.date() == today),
            "active_products": sum(1 for r in rows if r.warehouse_state not in ("REJECTED", "DISPATCHED")),
            "under_inspection": sum(1 for r in rows if r.inspection_status in ("PENDING", "UNDER_INSPECTION", "MANUAL_REVIEW")),
        }
    finally:
        session.close()


@router.get("/products/export/csv")
def export_products():
    session = SessionLocal()
    try:
        rows = session.query(Product).order_by(Product.id.desc()).limit(50000).all()
        csv_text = export_products_csv(rows)
    finally:
        session.close()
    return StreamingResponse(
        iter([csv_text]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=products_report.csv"},
    )


@router.get("/products")
def list_products(
    search: Optional[str] = None,
    category: Optional[str] = None,
    batch_id: Optional[int] = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    session = SessionLocal()
    try:
        q = session.query(Product)
        if category:
            q = q.filter_by(category=category)
        if batch_id:
            q = q.filter_by(batch_id=batch_id)
        rows = q.order_by(Product.id.desc()).limit(limit).all()
        if search:
            s = search.lower()
            rows = [r for r in rows if s in r.product_id.lower() or s in (r.label or "").lower() or s in (r.barcode or "").lower()]
        return {"products": [serialize_product(r) for r in rows]}
    finally:
        session.close()


@router.post("/products", status_code=201)
def create_product(payload: ProductCreate, actor: dict = Depends(get_optional_user)):
    pid = generate_product_id("PRD")
    session = SessionLocal()
    try:
        p = Product(
            product_id=pid,
            category=payload.category.value,
            label=payload.label,
            batch_id=payload.batch_id,
            camera_code=payload.camera_code,
            confidence=payload.confidence,
            barcode=payload.barcode,
            location_code=payload.location_code,
            warehouse_state=payload.warehouse_state.value,
            inspection_status="PENDING",
        )
        session.add(p)
        session.add(ProductEvent(product_id=pid, event_type="CREATED", status="PENDING", details_json=json.dumps({"label": payload.label})))
        session.commit()
        session.refresh(p)
        out = serialize_product(p)
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "PRODUCT_CREATED", "product", pid, {"category": payload.category.value})
    return out


@router.get("/products/{product_id}")
def get_product(product_id: str):
    session = SessionLocal()
    try:
        p = session.query(Product).filter_by(product_id=product_id).first()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found.")
        return serialize_product(p)
    finally:
        session.close()


@router.patch("/products/{product_id}")
def update_product(product_id: str, payload: ProductUpdate, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        p = session.query(Product).filter_by(product_id=product_id).first()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found.")
        changes = {}
        if payload.category is not None:
            p.category = payload.category.value
            changes["category"] = p.category
        if payload.status is not None:
            p.inspection_status = payload.status
            changes["inspection_status"] = p.inspection_status
        if payload.batch_id is not None:
            p.batch_id = payload.batch_id
            changes["batch_id"] = p.batch_id
        if payload.location_code is not None:
            p.location_code = payload.location_code
            changes["location_code"] = p.location_code
        if payload.warehouse_state is not None:
            p.warehouse_state = payload.warehouse_state.value
            changes["warehouse_state"] = p.warehouse_state
        if payload.barcode is not None:
            p.barcode = payload.barcode
            changes["barcode"] = p.barcode
        session.add(ProductEvent(product_id=product_id, event_type="UPDATED", status=p.inspection_status, details_json=json.dumps(changes)))
        session.commit()
        out = serialize_product(p)
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "PRODUCT_UPDATED", "product", product_id, changes)
    return out


@router.get("/products/{product_id}/history")
def product_history(product_id: str):
    session = SessionLocal()
    try:
        p = session.query(Product).filter_by(product_id=product_id).first()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found.")
        events = session.query(ProductEvent).filter_by(product_id=product_id).order_by(ProductEvent.id.desc()).all()
        return {
            "product": serialize_product(p),
            "timeline": [
                {
                    "id": e.id,
                    "event_type": e.event_type,
                    "status": e.status,
                    "severity": e.severity,
                    "confidence": e.confidence,
                    "details": json.loads(e.details_json or "{}"),
                    "created_at": e.created_at.isoformat() + "Z",
                }
                for e in events
            ],
        }
    finally:
        session.close()


@router.delete("/products/{product_id}")
def delete_product(product_id: str, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        p = session.query(Product).filter_by(product_id=product_id).first()
        if not p:
            raise HTTPException(status_code=404, detail="Product not found.")
        session.delete(p)
        session.commit()
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "PRODUCT_DELETED", "product", product_id)
    return {"deleted": True, "product_id": product_id}


# ---------------------------------------------------------------------------
# Steel Detection & Tracking Module
# ---------------------------------------------------------------------------

@router.get("/steel/analytics")
def steel_analytics():
    session = SessionLocal()
    try:
        rows = session.query(SteelProduct).all()
        type_dist: dict[str, int] = {}
        for r in rows:
            type_dist[r.steel_type] = type_dist.get(r.steel_type, 0) + 1
        return {
            "steel_count": len(rows),
            "active_steel_items": sum(1 for r in rows if r.status in ("ACTIVE", "PENDING", "UNDER_INSPECTION")),
            "completed_inspection": sum(1 for r in rows if r.status in ("COMPLETED", "PASSED", "FAILED")),
            "pending_inspection": sum(1 for r in rows if r.status == "PENDING"),
            "steel_type_distribution": type_dist,
        }
    finally:
        session.close()


@router.get("/steel/search")
def search_steel(q: str = Query(..., min_length=1)):
    needle = q.lower()
    session = SessionLocal()
    try:
        rows = session.query(SteelProduct).order_by(SteelProduct.id.desc()).limit(500).all()
        matched = [
            serialize_steel(r)
            for r in rows
            if needle in r.steel_id.lower()
            or needle in (r.product_id or "").lower()
            or needle in r.steel_type.lower()
            or needle in (r.camera or "").lower()
        ]
        return {"results": matched}
    finally:
        session.close()


@router.get("/steel/export/csv")
def export_steel():
    session = SessionLocal()
    try:
        rows = session.query(SteelProduct).order_by(SteelProduct.id.desc()).limit(50000).all()
        csv_text = export_steel_csv(rows)
    finally:
        session.close()
    return StreamingResponse(
        iter([csv_text]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=steel_products_report.csv"},
    )


@router.get("/steel/history")
def steel_history(limit: int = Query(default=100, ge=1, le=500)):
    session = SessionLocal()
    try:
        rows = session.query(SteelProduct).order_by(SteelProduct.id.desc()).limit(limit).all()
        return {"history": [serialize_steel(r) for r in rows]}
    finally:
        session.close()


@router.get("/steel")
def list_steel(
    steel_type: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=500),
):
    session = SessionLocal()
    try:
        q = session.query(SteelProduct)
        if steel_type:
            q = q.filter_by(steel_type=steel_type)
        if status:
            q = q.filter_by(status=status)
        rows = q.order_by(SteelProduct.id.desc()).limit(limit).all()
        return {"steel_products": [serialize_steel(r) for r in rows]}
    finally:
        session.close()


@router.post("/steel", status_code=201)
def register_steel(payload: SteelProductCreate, actor: dict = Depends(get_optional_user)):
    steel_id = generate_product_id("STL")
    area = round(payload.width_mm * payload.height_mm, 1)
    session = SessionLocal()
    try:
        sp = SteelProduct(
            steel_id=steel_id,
            product_id=payload.product_id,
            batch_id=payload.batch_id,
            steel_type=payload.steel_type.value,
            width=payload.width_mm,
            height=payload.height_mm,
            length=payload.length_mm,
            surface_area=area,
            confidence=payload.confidence,
            camera=payload.camera_code,
            line_code=payload.line_code,
            status="PENDING",
        )
        session.add(sp)
        session.commit()
        session.refresh(sp)
        out = serialize_steel(sp)
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "STEEL_CREATED", "steel", steel_id, {"steel_type": payload.steel_type.value})
    return out


@router.post("/steel/detect")
async def detect_steel_products(
    file: UploadFile = File(...),
    camera_code: str = Form("CAM-LINE-01"),
    line_code: str = Form("LINE-01"),
    batch_id: Optional[int] = Form(None),
    roi_x1: float = Form(0.02),
    roi_y1: float = Form(0.02),
    roi_x2: float = Form(0.98),
    roi_y2: float = Form(0.98),
):
    """Detects & tracks steel products before defect inspection with ROI & partial-box rejection."""
    raw = await file.read()
    arr = np.frombuffer(raw, dtype=np.uint8)
    image_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if image_bgr is None:
        raise HTTPException(status_code=400, detail="Could not decode image.")

    img_h, img_w = image_bgr.shape[:2]
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 40, 130)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    raw_dets = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        box = (float(x), float(y), float(x + w), float(y + h))
        if is_partial_detection(box, img_w, img_h):
            continue
        raw_dets.append({
            "class_name": classify_steel_type(image_bgr[y:y+h, x:x+w], float(w), float(h)),
            "confidence": round(min(96.0, 55.0 + (cv2.contourArea(c) / float(max(1, img_w * img_h))) * 90.0), 2),
            "bbox": {"x1": x, "y1": y, "x2": x + w, "y2": y + h},
        })

    tracked = steel_tracker.update(
        raw_dets[:8],
        image_bgr,
        roi=(roi_x1, roi_y1, roi_x2, roi_y2),
        save_snapshots=True,
        id_prefix="STL",
    )

    saved = []
    session = SessionLocal()
    try:
        for item in tracked:
            sp = SteelProduct(
                steel_id=item["product_id"],
                batch_id=batch_id,
                steel_type=item["class_name"],
                width=item["width_mm"],
                height=item["height_mm"],
                length=max(item["width_mm"], item["height_mm"]),
                surface_area=item["surface_area_mm2"],
                orientation_deg=item["orientation_deg"],
                position_json=json.dumps({
                    "cx": round((item["bbox"]["x1"] + item["bbox"]["x2"]) / 2.0, 1),
                    "cy": round((item["bbox"]["y1"] + item["bbox"]["y2"]) / 2.0, 1),
                }),
                bbox_json=json.dumps(item["bbox"]),
                confidence=item["confidence"],
                camera=camera_code,
                line_code=line_code,
                status="PENDING",
                image_path=item["snapshot_path"],
            )
            session.add(sp)
            session.flush()
            saved.append(serialize_steel(sp))
        session.commit()
    finally:
        session.close()

    return {"detected_count": len(saved), "roi": [roi_x1, roi_y1, roi_x2, roi_y2], "steel_products": saved}


# ---------------------------------------------------------------------------
# Batch Management
# ---------------------------------------------------------------------------

@router.get("/batches")
def list_batches():
    session = SessionLocal()
    try:
        rows = session.query(Batch).order_by(Batch.id.desc()).all()
        out = []
        for b in rows:
            prods = session.query(Product).filter_by(batch_id=b.id).all()
            out.append({
                "id": b.id,
                "batch_code": b.batch_code,
                "name": b.name,
                "category": b.category,
                "line_id": b.line_id,
                "target_quantity": b.target_quantity,
                "product_count": len(prods),
                "passed_count": sum(1 for p in prods if p.inspection_status == "PASSED"),
                "failed_count": sum(1 for p in prods if p.inspection_status == "FAILED"),
                "status": b.status,
                "created_at": b.created_at.isoformat() + "Z",
                "completed_at": b.completed_at.isoformat() + "Z" if b.completed_at else None,
            })
        return {"batches": out}
    finally:
        session.close()


@router.post("/batches", status_code=201)
def create_batch(payload: BatchCreate, actor: dict = Depends(get_optional_user)):
    code = payload.batch_code or generate_product_id("BAT")
    session = SessionLocal()
    try:
        if session.query(Batch).filter_by(batch_code=code).first():
            raise HTTPException(status_code=409, detail="Batch code already exists.")
        b = Batch(
            batch_code=code,
            name=payload.name,
            category=payload.category.value,
            line_id=payload.line_id,
            target_quantity=payload.target_quantity,
            status="ACTIVE",
        )
        session.add(b)
        session.commit()
        session.refresh(b)
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "BATCH_CREATED", "batch", code, {"name": payload.name})
    return {"id": b.id, "batch_code": b.batch_code, "name": b.name, "status": b.status, "category": b.category}


@router.post("/batches/{batch_id}/assign")
def assign_products_to_batch(batch_id: int, payload: BatchAssignRequest, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        b = session.query(Batch).filter_by(id=batch_id).first()
        if not b:
            raise HTTPException(status_code=404, detail="Batch not found.")
        updated = 0
        for pid in payload.product_ids:
            p = session.query(Product).filter_by(product_id=pid).first()
            if p:
                p.batch_id = batch_id
                updated += 1
        session.commit()
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "BATCH_ASSIGNED", "batch", str(batch_id), {"assigned": updated})
    return {"batch_id": batch_id, "assigned": updated}


@router.post("/batches/{batch_id}/complete")
def complete_batch(batch_id: int, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        b = session.query(Batch).filter_by(id=batch_id).first()
        if not b:
            raise HTTPException(status_code=404, detail="Batch not found.")
        b.status = "COMPLETED"
        b.completed_at = utcnow()
        code = b.batch_code
        session.commit()
    finally:
        session.close()
    log_audit(actor["username"], actor["role"], "BATCH_COMPLETED", "batch", code)
    create_alert("BATCH_COMPLETED", AlertSeverity.INFO.value, f"Batch {code} marked COMPLETED.", source=code)
    return {"batch_id": batch_id, "batch_code": code, "status": "COMPLETED"}


@router.get("/batches/{batch_id}/export")
def export_batch_report(batch_id: int):
    session = SessionLocal()
    try:
        b = session.query(Batch).filter_by(id=batch_id).first()
        if not b:
            raise HTTPException(status_code=404, detail="Batch not found.")
        prods = session.query(Product).filter_by(batch_id=batch_id).all()
        csv_text = export_products_csv(prods)
        code = b.batch_code
    finally:
        session.close()
    return StreamingResponse(
        iter([csv_text]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=batch_{code}.csv"},
    )


# ---------------------------------------------------------------------------
# Manual Review Queue
# ---------------------------------------------------------------------------

@router.get("/review-queue")
def list_review_queue(status: Optional[str] = None):
    session = SessionLocal()
    try:
        q = session.query(ReviewQueueItem)
        if status:
            q = q.filter_by(status=status)
        rows = q.order_by(ReviewQueueItem.id.desc()).limit(200).all()
        return {
            "items": [
                {
                    "id": r.id,
                    "inspection_ref": r.inspection_ref,
                    "product_id": r.product_id,
                    "mode": r.mode,
                    "confidence": r.confidence,
                    "threshold_used": r.threshold_used,
                    "primary_label": r.primary_label,
                    "severity": r.severity,
                    "status": r.status,
                    "decision": r.decision,
                    "reviewer_username": r.reviewer_username,
                    "reviewer_note": r.reviewer_note,
                    "created_at": r.created_at.isoformat() + "Z",
                    "decided_at": r.decided_at.isoformat() + "Z" if r.decided_at else None,
                }
                for r in rows
            ]
        }
    finally:
        session.close()


@router.post("/review-queue/{item_id}/decide")
def decide_review_item(item_id: int, payload: ReviewDecisionRequest, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        item = session.query(ReviewQueueItem).filter_by(id=item_id).first()
        if not item:
            raise HTTPException(status_code=404, detail="Review item not found.")
        item.status = "DECIDED"
        item.decision = payload.decision.value
        item.reviewer_username = actor["username"]
        item.reviewer_note = payload.reviewer_note
        item.decided_at = utcnow()
        if item.product_id:
            prod = session.query(Product).filter_by(product_id=item.product_id).first()
            if prod:
                prod.inspection_status = "PASSED" if payload.decision.value == "APPROVED" else "FAILED"
                prod.warehouse_state = (
                    "READY_FOR_DISPATCH"
                    if payload.decision.value == "APPROVED"
                    else "REJECTED"
                    if payload.decision.value == "REJECTED"
                    else "HOLD"
                )
        session.commit()
    finally:
        session.close()

    log_audit(
        actor["username"],
        actor["role"],
        "REVIEW_DECISION",
        "review_queue",
        str(item_id),
        {"decision": payload.decision.value, "note": payload.reviewer_note},
    )
    return {"id": item_id, "status": "DECIDED", "decision": payload.decision.value, "reviewer": actor["username"]}


# ---------------------------------------------------------------------------
# Audit Logs, Alerts & Recommendations
# ---------------------------------------------------------------------------

@router.get("/audit-logs")
def list_audit_logs(limit: int = Query(default=100, ge=1, le=500)):
    session = SessionLocal()
    try:
        rows = session.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit).all()
        return {
            "logs": [
                {
                    "id": l.id,
                    "actor": l.actor,
                    "role": l.role,
                    "action": l.action,
                    "entity_type": l.entity_type,
                    "entity_id": l.entity_id,
                    "metadata": json.loads(l.metadata_json or "{}"),
                    "created_at": l.created_at.isoformat() + "Z",
                }
                for l in rows
            ]
        }
    finally:
        session.close()


@router.get("/alerts")
def list_alerts(unacknowledged_only: bool = False):
    session = SessionLocal()
    try:
        q = session.query(Alert)
        if unacknowledged_only:
            q = q.filter_by(acknowledged=False)
        rows = q.order_by(Alert.id.desc()).limit(100).all()
        return {
            "alerts": [
                {
                    "id": a.id,
                    "alert_type": a.alert_type,
                    "severity": a.severity,
                    "message": a.message,
                    "source": a.source,
                    "acknowledged": a.acknowledged,
                    "acknowledged_by": a.acknowledged_by,
                    "created_at": a.created_at.isoformat() + "Z",
                }
                for a in rows
            ]
        }
    finally:
        session.close()


@router.post("/alerts/{alert_id}/ack")
def acknowledge_alert(alert_id: int, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        a = session.query(Alert).filter_by(id=alert_id).first()
        if not a:
            raise HTTPException(status_code=404, detail="Alert not found.")
        a.acknowledged = True
        a.acknowledged_by = actor["username"]
        session.commit()
    finally:
        session.close()
    return {"id": alert_id, "acknowledged": True}


# ---------------------------------------------------------------------------
# Shift Analytics, Production Horizons & AI Recommendations
# ---------------------------------------------------------------------------

@router.get("/analytics/shifts")
def shift_analytics():
    session = SessionLocal()
    try:
        rows = session.query(Inspection).all()
        shifts = {
            "morning": {"total": 0, "pass": 0, "fail": 0, "defect_rate": 0.0},
            "evening": {"total": 0, "pass": 0, "fail": 0, "defect_rate": 0.0},
            "night": {"total": 0, "pass": 0, "fail": 0, "defect_rate": 0.0},
        }
        for r in rows:
            s = classify_shift(r.timestamp)
            shifts[s]["total"] += 1
            if r.status == "PASS":
                shifts[s]["pass"] += 1
            else:
                shifts[s]["fail"] += 1
        for s in shifts.values():
            s["defect_rate"] = round((s["fail"] / s["total"]) * 100.0, 1) if s["total"] else 0.0
        return {"shifts": shifts}
    finally:
        session.close()


@router.get("/analytics/production")
def production_summary():
    session = SessionLocal()
    try:
        rows = session.query(Inspection).all()
        now = utcnow()
        d1 = now - datetime.timedelta(days=1)
        d7 = now - datetime.timedelta(days=7)
        d30 = now - datetime.timedelta(days=30)

        def bucket(items):
            t = len(items)
            p = sum(1 for x in items if x.status == "PASS")
            return {"total": t, "pass": p, "fail": t - p, "defect_rate": round(((t - p) / t) * 100.0, 1) if t else 0.0}

        return {
            "daily": bucket([r for r in rows if r.timestamp >= d1]),
            "weekly": bucket([r for r in rows if r.timestamp >= d7]),
            "monthly": bucket([r for r in rows if r.timestamp >= d30]),
        }
    finally:
        session.close()


@router.get("/analytics/recommendations")
def ai_recommendations():
    stats = get_stats()
    cams = list_cameras()["cameras"]
    session = SessionLocal()
    try:
        quality_alerts = session.query(Alert).filter_by(alert_type="CAMERA_QUALITY", acknowledged=False).count()
    finally:
        session.close()
    return {"recommendations": build_recommendations(stats, cams, quality_alerts)}


# ---------------------------------------------------------------------------
# Warehouse Management (WMS) & ERP Integration APIs
# ---------------------------------------------------------------------------

@router.get("/wms/movements")
def list_movements(limit: int = Query(default=100, ge=1, le=500)):
    session = SessionLocal()
    try:
        rows = session.query(WarehouseMovement).order_by(WarehouseMovement.id.desc()).limit(limit).all()
        return {
            "movements": [
                {
                    "id": m.id,
                    "product_id": m.product_id,
                    "barcode": m.barcode,
                    "from_location": m.from_location,
                    "to_location": m.to_location,
                    "state": m.state,
                    "quantity": m.quantity,
                    "actor": m.actor,
                    "notes": m.notes,
                    "created_at": m.created_at.isoformat() + "Z",
                }
                for m in rows
            ]
        }
    finally:
        session.close()


@router.post("/wms/movements", status_code=201)
def create_movement(payload: WarehouseMovementCreate, actor: dict = Depends(get_optional_user)):
    session = SessionLocal()
    try:
        prod = session.query(Product).filter_by(product_id=payload.product_id).first()
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found.")
        m = WarehouseMovement(
            product_id=payload.product_id,
            barcode=payload.barcode or prod.barcode,
            from_location=payload.from_location or prod.location_code,
            to_location=payload.to_location,
            state=payload.state.value,
            quantity=payload.quantity,
            actor=actor["username"],
            notes=payload.notes,
        )
        prod.location_code = payload.to_location
        prod.warehouse_state = payload.state.value
        session.add(m)
        session.add(ProductEvent(
            product_id=payload.product_id,
            event_type="WMS_MOVEMENT",
            status=payload.state.value,
            details_json=json.dumps({"to": payload.to_location, "qty": payload.quantity}),
        ))
        ready_count = session.query(Product).filter_by(warehouse_state="READY_FOR_DISPATCH").count()
        session.commit()
    finally:
        session.close()

    if ready_count < LOW_INVENTORY_READY_LIMIT:
        create_alert(
            "LOW_INVENTORY",
            AlertSeverity.WARNING.value,
            f"Ready-for-dispatch count ({ready_count}) is below minimum threshold ({LOW_INVENTORY_READY_LIMIT}).",
            source="WMS",
        )
    log_audit(actor["username"], actor["role"], "WMS_MOVEMENT", "product", payload.product_id, {"to": payload.to_location, "state": payload.state.value})
    return {"product_id": payload.product_id, "to_location": payload.to_location, "state": payload.state.value}


@router.get("/wms/barcode/{code}")
def lookup_barcode(code: str):
    session = SessionLocal()
    try:
        p = session.query(Product).filter((Product.barcode == code) | (Product.product_id == code)).first()
        if not p:
            raise HTTPException(status_code=404, detail="No product found for barcode or Product ID.")
        return serialize_product(p)
    finally:
        session.close()


@router.get("/erp/export/qc-events")
def erp_qc_events(limit: int = Query(default=100, ge=1, le=500)):
    """Structured ERP/WMS integration payload (Oracle Fusion / SAP QM compatible schema)."""
    session = SessionLocal()
    try:
        inspections = session.query(Inspection).order_by(Inspection.id.desc()).limit(limit).all()
        events = [
            {
                "event_id": f"QCE-{r.id}",
                "schema_version": "1.0",
                "facility_code": "FAC-01",
                "line_code": "LINE-01",
                "timestamp_utc": r.timestamp.isoformat() + "Z",
                "inspection_mode": r.mode or "defects",
                "item_sku_or_lpn": r.sku,
                "decision": r.status,
                "wms_disposition": r.disposition or ("ACCEPT" if r.status == "PASS" else "QUARANTINE"),
                "severity": r.severity,
                "primary_object": r.primary_object,
                "primary_defect": r.primary_defect,
                "confidence_pct": r.primary_confidence,
                "defects": json.loads(r.all_defects_json or "[]"),
            }
            for r in inspections
        ]
        return {"source_system": "OptiQC-WMS", "event_count": len(events), "events": events}
    finally:
        session.close()
