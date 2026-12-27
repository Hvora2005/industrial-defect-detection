"""
FastAPI backend for the AI Industrial Defect Detection system.

Endpoints:
    GET  /health       -> server + model status + supported modes
    POST /detect       -> live camera frames / capture-and-inspect (phone)
    POST /upload       -> gallery image uploads (phone)
    GET  /monitor      -> laptop console page (live feed + results)
    GET  /dashboard    -> history & statistics dashboard
    WS   /ws/monitor   -> pushes every detection result to connected laptop consoles
"""

import time
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import router as v1_router
from app.infrastructure.models import init_enterprise_db
from app.services.auth import seed_default_users
from app.services.platform import record_inspection_artifacts, seed_default_hierarchy
from config import CONF_THRESHOLD, DEFAULT_MODE, OBJECT_CONF_THRESHOLD, RUST_CONF_THRESHOLD, SUPPORTED_MODES
from database import get_recent_inspections, get_stats, get_trend, save_inspection
from detector import detector
from reports import build_csv, build_pdf

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# Initialize enterprise QMS schema and default hierarchy/RBAC accounts (idempotent)
init_enterprise_db()
seed_default_hierarchy()
seed_default_users()

app = FastAPI(
    title="OptiQC Enterprise AI Quality Management Platform",
    version="2.0.0",
    description="Dual/triple-model CV inspection with Product Tracking, Steel Inspection, WMS, RBAC, and ERP APIs.",
)
app.include_router(v1_router)

# Permissive CORS for local LAN dev; restrict origins before production deployment.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

monitor_clients: list[WebSocket] = []


async def broadcast_to_monitors(result: dict):
    dead_clients = []
    for client in monitor_clients:
        try:
            await client.send_json(result)
        except Exception:
            dead_clients.append(client)
    for client in dead_clients:
        monitor_clients.remove(client)


async def _read_image_from_upload(file: UploadFile) -> np.ndarray:
    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Empty file")

    np_array = np.frombuffer(contents, dtype=np.uint8)
    image_bgr = cv2.imdecode(np_array, cv2.IMREAD_COLOR)
    if image_bgr is None:
        raise HTTPException(status_code=400, detail="Could not decode image. Is it a valid JPEG/PNG?")
    return image_bgr


app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_frontend():
    return FileResponse(str(FRONTEND_DIR / "index.html"))


@app.get("/monitor")
def serve_monitor():
    return FileResponse(str(FRONTEND_DIR / "monitor.html"))


@app.get("/dashboard")
def serve_dashboard():
    return FileResponse(str(FRONTEND_DIR / "dashboard.html"))


@app.get("/products")
def serve_products():
    return FileResponse(str(FRONTEND_DIR / "products.html"))


@app.get("/steel")
def serve_steel():
    return FileResponse(str(FRONTEND_DIR / "steel.html"))


@app.get("/operations")
def serve_operations():
    return FileResponse(str(FRONTEND_DIR / "operations.html"))


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model_loaded": True,
        "defect_model_loaded": True,
        "object_model_loaded": detector.object_model_loaded,
        "object_model_name": detector.object_model_name,
        "rust_model_loaded": detector.rust_model_loaded,
        "default_mode": DEFAULT_MODE,
        "default_conf": CONF_THRESHOLD,
        "default_object_conf": OBJECT_CONF_THRESHOLD,
        "default_rust_conf": RUST_CONF_THRESHOLD,
        "modes": list(SUPPORTED_MODES),
        "classes": list(detector.class_names.values()),
        "rust_classes": [v for v in detector.rust_class_names.values() if v.lower() != "car"],
        "object_classes_count": len(detector.object_class_names),
    }


@app.post("/detect")
async def detect(
    file: UploadFile = File(...),
    mode: str = Form(DEFAULT_MODE),
    conf: float | None = Form(None),
    sku: str | None = Form(None),
):
    """Used for live camera frames and 'Capture & Inspect'."""
    image_bgr = await _read_image_from_upload(file)
    t0 = time.perf_counter()
    result = detector.predict(image_bgr, mode=mode, conf=conf, sku=sku)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    save_inspection(result)
    try:
        artifacts = record_inspection_artifacts(result, elapsed_ms=elapsed_ms)
        result["tracked_product_ids"] = artifacts["product_ids"]
        result["queued_for_review"] = artifacts["queued_for_review"]
    except Exception:
        pass
    await broadcast_to_monitors(result)
    return result


@app.post("/upload")
async def upload(
    file: UploadFile = File(...),
    mode: str = Form(DEFAULT_MODE),
    conf: float | None = Form(None),
    sku: str | None = Form(None),
):
    """Used for gallery image uploads. Same processing as /detect."""
    image_bgr = await _read_image_from_upload(file)
    t0 = time.perf_counter()
    result = detector.predict(image_bgr, mode=mode, conf=conf, sku=sku)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    save_inspection(result)
    try:
        artifacts = record_inspection_artifacts(result, elapsed_ms=elapsed_ms)
        result["tracked_product_ids"] = artifacts["product_ids"]
        result["queued_for_review"] = artifacts["queued_for_review"]
    except Exception:
        pass
    await broadcast_to_monitors(result)
    return result


@app.get("/history")
def history(limit: int = 50):
    return {"inspections": get_recent_inspections(limit)}


@app.get("/stats")
def stats():
    return get_stats()


@app.get("/trend")
def trend(bucket_seconds: int = 60, limit_buckets: int = 15):
    return {"buckets": get_trend(bucket_seconds, limit_buckets)}


@app.get("/export/csv")
def export_csv():
    csv_text = build_csv()
    return StreamingResponse(
        iter([csv_text]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=inspection_history.csv"},
    )


@app.get("/export/pdf")
def export_pdf():
    pdf_bytes = build_pdf()
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=inspection_report.pdf"},
    )


@app.websocket("/ws/monitor")
async def ws_monitor(websocket: WebSocket):
    await websocket.accept()
    monitor_clients.append(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        if websocket in monitor_clients:
            monitor_clients.remove(websocket)
