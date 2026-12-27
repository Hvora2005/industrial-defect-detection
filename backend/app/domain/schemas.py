"""Pydantic v2 validation schemas for all /api/v1 enterprise endpoints."""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.domain.enums import (
    AlertSeverity,
    ProductCategory,
    ReviewDecision,
    SteelType,
    UserRole,
    WarehouseState,
)


class FactoryCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=24, pattern=r"^[A-Za-z0-9\-_]+$")
    name: str = Field(..., min_length=2, max_length=120)
    location: str = Field(default="Unspecified", max_length=120)


class LineCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=24, pattern=r"^[A-Za-z0-9\-_]+$")
    name: str = Field(..., min_length=2, max_length=120)
    factory_id: int


class CameraCreate(BaseModel):
    camera_code: str = Field(..., min_length=2, max_length=32, pattern=r"^[A-Za-z0-9\-_]+$")
    name: str = Field(..., min_length=2, max_length=120)
    line_id: int
    stream_url: Optional[str] = Field(default=None, max_length=255)


class CameraHeartbeat(BaseModel):
    fps: float = Field(ge=0.0, le=240.0)
    latency_ms: float = Field(ge=0.0, le=30000.0)
    status: Optional[str] = None


class BatchCreate(BaseModel):
    batch_code: Optional[str] = Field(default=None, max_length=40, pattern=r"^[A-Za-z0-9\-_]+$")
    name: str = Field(..., min_length=2, max_length=120)
    category: ProductCategory = ProductCategory.STEEL
    line_id: Optional[int] = None
    target_quantity: int = Field(default=100, ge=1, le=1000000)


class BatchAssignRequest(BaseModel):
    product_ids: list[str] = Field(..., min_length=1, max_length=500)


class ProductCreate(BaseModel):
    category: ProductCategory = ProductCategory.GENERAL
    label: str = Field(default="product", min_length=1, max_length=80)
    batch_id: Optional[int] = None
    camera_code: str = Field(default="CAM-LINE-01", max_length=32)
    confidence: float = Field(default=0.0, ge=0.0, le=100.0)
    barcode: Optional[str] = Field(default=None, max_length=80)
    location_code: Optional[str] = Field(default=None, max_length=40)
    warehouse_state: WarehouseState = WarehouseState.RECEIVED


class ProductUpdate(BaseModel):
    category: Optional[ProductCategory] = None
    status: Optional[str] = Field(default=None, max_length=40)
    batch_id: Optional[int] = None
    location_code: Optional[str] = Field(default=None, max_length=40)
    warehouse_state: Optional[WarehouseState] = None
    barcode: Optional[str] = Field(default=None, max_length=80)


class SteelProductCreate(BaseModel):
    product_id: Optional[str] = None
    batch_id: Optional[int] = None
    steel_type: SteelType = SteelType.PLATE
    width_mm: float = Field(default=0.0, ge=0.0)
    height_mm: float = Field(default=0.0, ge=0.0)
    length_mm: float = Field(default=0.0, ge=0.0)
    confidence: float = Field(default=0.0, ge=0.0, le=100.0)
    camera_code: str = Field(default="CAM-LINE-01", max_length=32)
    line_code: Optional[str] = Field(default="LINE-01", max_length=32)


class ReviewDecisionRequest(BaseModel):
    decision: ReviewDecision
    reviewer_note: str = Field(default="", max_length=500)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=60)
    password: str = Field(..., min_length=4, max_length=128)


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=60, pattern=r"^[A-Za-z0-9_.\-]+$")
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    role: UserRole = UserRole.OPERATOR


class WarehouseMovementCreate(BaseModel):
    product_id: str = Field(..., min_length=3, max_length=48)
    barcode: Optional[str] = Field(default=None, max_length=80)
    from_location: Optional[str] = Field(default=None, max_length=40)
    to_location: str = Field(..., min_length=2, max_length=40)
    state: WarehouseState
    quantity: int = Field(default=1, ge=1, le=100000)
    notes: str = Field(default="", max_length=300)


class RoiConfig(BaseModel):
    x1_ratio: float = Field(default=0.05, ge=0.0, lt=1.0)
    y1_ratio: float = Field(default=0.05, ge=0.0, lt=1.0)
    x2_ratio: float = Field(default=0.95, gt=0.0, le=1.0)
    y2_ratio: float = Field(default=0.95, gt=0.0, le=1.0)


class ApiMessage(BaseModel):
    message: str
    data: Optional[dict[str, Any]] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class AlertThresholdConfig(BaseModel):
    max_defect_rate_pct: float = Field(default=25.0, ge=1.0, le=100.0)
    min_inventory_ready: int = Field(default=10, ge=0, le=100000)
    review_confidence_pct: float = Field(default=55.0, ge=10.0, le=99.0)
    severity: AlertSeverity = AlertSeverity.WARNING
