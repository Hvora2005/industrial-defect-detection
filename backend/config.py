"""Central configuration for the backend server."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Trained NEU-DET steel-surface defect detector
MODEL_PATH = PROJECT_ROOT / "model" / "best.pt"

# Pretrained COCO YOLO11m model for accurate product / object detection (~0.66s at 640px on CPU)
OBJECT_MODEL_PATH = (
    PROJECT_ROOT / "yolo11m.pt"
    if (PROJECT_ROOT / "yolo11m.pt").exists()
    else PROJECT_ROOT / "yolo11n.pt"
)

# Pretrained YOLOv8n-seg rust / corrosion detector (CPU-friendly, ~0.15s at 640px)
RUST_MODEL_PATH = PROJECT_ROOT / "model" / "rust_corrosion.pt"
RUST_IGNORED_CLASSES = {"car"}

# Supported inspection modes
SUPPORTED_MODES = ("combined", "objects", "rust", "defects")
DEFAULT_MODE = "combined"

# Inference settings
# NEU-DET default calibrated via training/sweep_thresholds.py (best F1 = 0.716 at 0.35).
CONF_THRESHOLD = 0.35
# Higher object threshold reduces weak gadget misclassifications (e.g. mouse vs cell phone).
OBJECT_CONF_THRESHOLD = 0.45
RUST_CONF_THRESHOLD = 0.35

IMG_SIZE = 256         # matches NEU-DET training image size
OBJECT_IMG_SIZE = 640  # full YOLO resolution preserves small gadget details on CPU
RUST_IMG_SIZE = 640
NMS_IOU = 0.5          # slightly tighter NMS to reduce duplicate overlapping boxes

# Image quality gate thresholds (warnings only; never silently drops a capture)
BLUR_LAPLACIAN_THRESHOLD = 45.0
BRIGHTNESS_MIN = 35.0
BRIGHTNESS_MAX = 230.0

# Server settings
HOST = "0.0.0.0"       # bind to all interfaces so the phone can reach it over LAN
PORT = 8000
