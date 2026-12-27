"""Domain enumerations for the OptiQC Enterprise Quality Management Platform."""

from enum import Enum


class ProductCategory(str, Enum):
    STEEL = "steel"
    PLASTIC = "plastic"
    PCB = "pcb"
    AUTOMOTIVE_PARTS = "automotive_parts"
    BOTTLES = "bottles"
    PACKAGING = "packaging"
    GENERAL = "general"


class SteelType(str, Enum):
    PLATE = "steel_plate"
    COIL = "steel_coil"
    SHEET = "steel_sheet"
    ROD = "steel_rod"
    PIPE = "steel_pipe"
    BILLET = "billet"
    BAR = "bar"


class DefectSeverity(str, Enum):
    MINOR = "MINOR"
    MODERATE = "MODERATE"
    MAJOR = "MAJOR"       # kept for backward compatibility with existing records
    CRITICAL = "CRITICAL"


class InspectionStatus(str, Enum):
    PENDING = "PENDING"
    UNDER_INSPECTION = "UNDER_INSPECTION"
    PASSED = "PASSED"
    FAILED = "FAILED"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    COMPLETED = "COMPLETED"


class ReviewDecision(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    QUARANTINE = "QUARANTINE"
    REWORK = "REWORK"


class UserRole(str, Enum):
    ADMIN = "admin"
    SUPERVISOR = "supervisor"
    OPERATOR = "operator"


class WarehouseState(str, Enum):
    RECEIVED = "RECEIVED"
    HOLD = "HOLD"
    READY_FOR_DISPATCH = "READY_FOR_DISPATCH"
    REJECTED = "REJECTED"
    DISPATCHED = "DISPATCHED"


class ShiftName(str, Enum):
    MORNING = "morning"   # 06:00 - 13:59
    EVENING = "evening"   # 14:00 - 21:59
    NIGHT = "night"       # 22:00 - 05:59


class AlertSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class CameraStatus(str, Enum):
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
