"""Enterprise SQLAlchemy ORM models sharing the platform DB engine.

PostgreSQL-ready: override `DATABASE_URL` env var to move off SQLite with
zero repository code changes.
"""

import datetime
import os
from pathlib import Path

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

DEFAULT_DB = Path(__file__).resolve().parents[3] / "outputs" / "inspections.db"
DEFAULT_DB.parent.mkdir(parents=True, exist_ok=True)
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_DB}")

connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


class Factory(Base):
    __tablename__ = "qms_factories"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    location = Column(String(120), nullable=False, default="Default Facility")
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class ProductionLine(Base):
    __tablename__ = "qms_production_lines"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    factory_id = Column(Integer, ForeignKey("qms_factories.id"), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class Camera(Base):
    __tablename__ = "qms_cameras"

    id = Column(Integer, primary_key=True, autoincrement=True)
    camera_code = Column(String(32), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    line_id = Column(Integer, ForeignKey("qms_production_lines.id"), nullable=False)
    stream_url = Column(String(255), nullable=True)
    status = Column(String(20), nullable=False, default="ONLINE")
    fps = Column(Float, nullable=False, default=0.0)
    latency_ms = Column(Float, nullable=False, default=0.0)
    last_heartbeat = Column(DateTime, nullable=True, default=utcnow)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class User(Base):
    __tablename__ = "qms_users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(60), unique=True, nullable=False, index=True)
    full_name = Column(String(120), nullable=False)
    role = Column(String(20), nullable=False, default="operator")
    password_hash = Column(String(256), nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class Batch(Base):
    __tablename__ = "qms_batches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    batch_code = Column(String(40), unique=True, nullable=False, index=True)
    name = Column(String(120), nullable=False)
    category = Column(String(40), nullable=False, default="steel")
    line_id = Column(Integer, ForeignKey("qms_production_lines.id"), nullable=True)
    target_quantity = Column(Integer, nullable=False, default=100)
    status = Column(String(24), nullable=False, default="ACTIVE")
    created_at = Column(DateTime, nullable=False, default=utcnow)
    completed_at = Column(DateTime, nullable=True)


class Product(Base):
    __tablename__ = "qms_products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(String(48), unique=True, nullable=False, index=True)
    track_id = Column(Integer, nullable=True, index=True)
    category = Column(String(40), nullable=False, default="general", index=True)
    label = Column(String(80), nullable=False, default="product")
    batch_id = Column(Integer, ForeignKey("qms_batches.id"), nullable=True, index=True)
    camera_code = Column(String(32), nullable=False, default="CAM-LINE-01")
    line_code = Column(String(32), nullable=True, default="LINE-01")
    confidence = Column(Float, nullable=False, default=0.0)
    width_px = Column(Float, nullable=False, default=0.0)
    height_px = Column(Float, nullable=False, default=0.0)
    orientation_deg = Column(Float, nullable=False, default=0.0)
    in_roi = Column(Boolean, nullable=False, default=True)
    inspection_duration_ms = Column(Float, nullable=False, default=0.0)
    bbox_json = Column(Text, nullable=False, default="{}")
    inspection_status = Column(String(32), nullable=False, default="UNDER_INSPECTION", index=True)
    warehouse_state = Column(String(32), nullable=False, default="RECEIVED")
    barcode = Column(String(80), nullable=True, index=True)
    location_code = Column(String(40), nullable=True)
    image_path = Column(String(255), nullable=True)
    timestamp = Column(DateTime, nullable=False, default=utcnow, index=True)


class SteelProduct(Base):
    __tablename__ = "qms_steel_products"

    id = Column(Integer, primary_key=True, autoincrement=True)
    steel_id = Column(String(48), unique=True, nullable=False, index=True)
    product_id = Column(String(48), ForeignKey("qms_products.product_id"), nullable=True, index=True)
    batch_id = Column(Integer, ForeignKey("qms_batches.id"), nullable=True, index=True)
    steel_type = Column(String(40), nullable=False, index=True)
    width = Column(Float, nullable=False, default=0.0)
    height = Column(Float, nullable=False, default=0.0)
    length = Column(Float, nullable=False, default=0.0)
    surface_area = Column(Float, nullable=False, default=0.0)
    orientation_deg = Column(Float, nullable=False, default=0.0)
    position_json = Column(Text, nullable=False, default="{}")
    bbox_json = Column(Text, nullable=False, default="{}")
    confidence = Column(Float, nullable=False, default=0.0)
    camera = Column(String(32), nullable=False, default="CAM-LINE-01")
    line_code = Column(String(32), nullable=True, default="LINE-01")
    status = Column(String(32), nullable=False, default="PENDING", index=True)
    image_path = Column(String(255), nullable=True)
    timestamp = Column(DateTime, nullable=False, default=utcnow, index=True)


class ProductEvent(Base):
    __tablename__ = "qms_product_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(String(48), nullable=False, index=True)
    event_type = Column(String(48), nullable=False)
    status = Column(String(32), nullable=True)
    severity = Column(String(20), nullable=True)
    confidence = Column(Float, nullable=True)
    details_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime, nullable=False, default=utcnow)


class ReviewQueueItem(Base):
    __tablename__ = "qms_review_queue"

    id = Column(Integer, primary_key=True, autoincrement=True)
    inspection_ref = Column(String(64), nullable=True)
    product_id = Column(String(48), nullable=True, index=True)
    mode = Column(String(24), nullable=False, default="combined")
    confidence = Column(Float, nullable=False, default=0.0)
    threshold_used = Column(Float, nullable=False, default=55.0)
    primary_label = Column(String(80), nullable=True)
    severity = Column(String(20), nullable=True)
    status = Column(String(24), nullable=False, default="PENDING", index=True)
    decision = Column(String(24), nullable=True)
    reviewer_username = Column(String(60), nullable=True)
    reviewer_note = Column(Text, nullable=True)
    snapshot_path = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    decided_at = Column(DateTime, nullable=True)


class AuditLog(Base):
    __tablename__ = "qms_audit_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    actor = Column(String(60), nullable=False, default="system")
    role = Column(String(24), nullable=False, default="system")
    action = Column(String(80), nullable=False, index=True)
    entity_type = Column(String(48), nullable=False)
    entity_id = Column(String(64), nullable=True)
    metadata_json = Column(Text, nullable=False, default="{}")
    created_at = Column(DateTime, nullable=False, default=utcnow, index=True)


class Alert(Base):
    __tablename__ = "qms_alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    alert_type = Column(String(48), nullable=False, index=True)
    severity = Column(String(20), nullable=False, default="WARNING")
    message = Column(String(280), nullable=False)
    source = Column(String(80), nullable=True)
    acknowledged = Column(Boolean, nullable=False, default=False)
    acknowledged_by = Column(String(60), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow, index=True)


class WarehouseMovement(Base):
    __tablename__ = "qms_warehouse_movements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(String(48), nullable=False, index=True)
    barcode = Column(String(80), nullable=True, index=True)
    from_location = Column(String(40), nullable=True)
    to_location = Column(String(40), nullable=False)
    state = Column(String(32), nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    actor = Column(String(60), nullable=False, default="operator")
    notes = Column(String(300), nullable=False, default="")
    created_at = Column(DateTime, nullable=False, default=utcnow, index=True)


def init_enterprise_db() -> None:
    Base.metadata.create_all(engine)
