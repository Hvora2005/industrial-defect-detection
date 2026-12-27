# Steel & WMS Datasets Guide

## 1. Ready on disk right now

| Asset | Path | Purpose | Status |
|---|---|---|---|
| **NEU-DET** (6 steel classes) | `dataset/` | Original steel surface benchmark (1,416 train / 354 val / 30 test) | Ready |
| **NEU-DET (train-cleaned)** | `dataset_cleaned_train_only/` | Duplicate box removed from `patches_198.txt`; val/test untouched | Ready |
| **YOLO11m (COCO, 80 objects)** | `yolo11m.pt` | Much stronger product detection than `yolo11n.pt` (e.g. `mouse` vs `cell phone`) | Ready |
| **Rust & Corrosion (`Lite_YOLO8_v1.pt`)** | `model/rust_corrosion.pt` | CPU-friendly rust/corrosion instance segmentation from `Decizez/yolov-corrosion-detection` (AGPL-3.0) | Ready |

## 2. GC10-DET — 10-Class Steel Surface Defect Dataset (CC BY 4.0)

Adds **2,300 images / 2,300 YOLO labels** across 10 steel defect classes:
`crease`, `crescent_gap`, `inclusion`, `oil_spot`, `punching_hole`, `rolled_pit`, `silk_spot`, `waist_folding`, `water_spot`, `welding_line`.

Download into `dataset_gc10/`:
```powershell
venv\Scripts\python.exe training\download_gc10_det.py
```

Train a separate GC10 model (does not overwrite `model/best.pt`):
```powershell
venv\Scripts\yolo.exe detect train model=yolo11s.pt data=dataset_gc10\data.yaml imgsz=320 epochs=60 batch=8 device=cpu project=training\runs name=gc10_det
```
*(Recommended: run training on Google Colab / GPU for 10–20× faster epochs, then drop the resulting `best.pt` into `model/gc10_best.pt`.)*

## 3. Additional WMS Datasets (Damaged Boxes, Books, Telecom Assets)

- **Cardboard Box Defects (CC BY 4.0):** search `Cardboard-Defects-Detection` on [Roboflow Universe](https://universe.roboflow.com/), export in **YOLOv11 TXT** format into `dataset_cardboard/`.
- **Damaged Books / Custom SKUs:** capture 50–100 phone photos per SKU (good vs damaged: bent corner, torn cover, water stain) under actual dock lighting, label with Roboflow / CVAT, and train `model/wms_best.pt`.

## 4. Resuming Steel Accuracy Experiment (`exp01_conservative_320`)

`training/runs/exp01_conservative_320/weights/last.pt` stopped at epoch **4 / 60**, already ahead of baseline epoch 4 (`mAP50 0.580` vs `0.431`).
Resume on CPU (~5 min/epoch) or train on Colab/GPU with `training/experiments/01_conservative_320.yaml` or `dataset_cleaned_train_only/data_train_cleaned.yaml`.
