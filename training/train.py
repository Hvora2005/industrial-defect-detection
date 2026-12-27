"""
Trains a YOLO object-detection model on the NEU-DET defect dataset.

Usage examples:
    python training/train.py
    python training/train.py --epochs 100 --imgsz 320 --batch 16 --device cpu
    python training/train.py --model yolo11s.pt --epochs 150 --device 0   (if you have a GPU)

After training, the best weights are copied to model/best.pt for the backend to use.
"""

import argparse
import shutil
from pathlib import Path

import yaml
from ultralytics import YOLO

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_YAML = PROJECT_ROOT / "dataset" / "data.yaml"
MODEL_OUT_DIR = PROJECT_ROOT / "model"

TRAIN_OVERRIDE_KEYS = {
    "model", "data", "epochs", "imgsz", "batch", "device", "patience", "optimizer",
    "lr0", "lrf", "momentum", "weight_decay", "warmup_epochs", "cos_lr",
    "box", "cls", "dfl", "hsv_h", "hsv_s", "hsv_v", "degrees", "translate",
    "scale", "shear", "perspective", "flipud", "fliplr", "mosaic", "close_mosaic",
    "mixup", "cutmix", "copy_paste", "erasing", "auto_augment", "seed", "workers",
}


def parse_args():
    parser = argparse.ArgumentParser(description="Train YOLO on the industrial defect dataset")
    parser.add_argument("--model", type=str, default="yolo11n.pt",
                         help="Base model to fine-tune (yolo11n.pt = nano, fastest on CPU; "
                              "yolo11s.pt/yolo11m.pt = larger, need a GPU for reasonable speed)")
    parser.add_argument("--data", type=Path, default=DATA_YAML,
                        help="Dataset YAML; experiments may use a generated training manifest while retaining val/test.")
    parser.add_argument("--epochs", type=int, default=80, help="Number of training epochs")
    parser.add_argument("--imgsz", type=int, default=320, help="Training image size (pixels)")
    parser.add_argument("--batch", type=int, default=16, help="Batch size")
    parser.add_argument("--conf", type=float, default=0.25,
                         help="Confidence threshold used later for validation/prediction display")
    parser.add_argument("--device", type=str, default="cpu",
                         help="'cpu', or GPU index e.g. '0' if you have an NVIDIA GPU with CUDA")
    parser.add_argument("--name", type=str, default="neu_det_run",
                         help="Name of this training run (used for the output folder)")
    parser.add_argument("--patience", type=int, default=20,
                         help="Early-stopping patience (epochs with no improvement)")
    parser.add_argument("--experiment", type=Path, default=None,
                        help="YAML experiment configuration. Its values are recorded with the run.")
    parser.add_argument("--promote", action="store_true",
                        help="Copy this run's best weights to model/best.pt after validation.")
    return parser.parse_args()


def apply_experiment(args):
    """Load a checked, versioned experiment configuration without touching data."""
    if args.experiment is None:
        return None
    config_path = args.experiment.resolve()
    if not config_path.exists():
        raise SystemExit(f"ERROR: experiment configuration not found: {config_path}")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    unknown = set(config) - TRAIN_OVERRIDE_KEYS - {"name", "description"}
    if unknown:
        raise SystemExit(f"ERROR: unsupported experiment keys: {', '.join(sorted(unknown))}")
    for key in TRAIN_OVERRIDE_KEYS:
        if key in config:
            setattr(args, key, Path(config[key]) if key == "data" else config[key])
    if "name" in config:
        args.name = config["name"]
    return config_path


def main():
    args = parse_args()
    experiment_path = apply_experiment(args)

    if not args.data.exists():
        raise SystemExit(
            f"ERROR: {args.data} not found. Run training/convert_voc_to_yolo.py first (Phase 2)."
        )

    print(f"Loading base model: {args.model}")
    model = YOLO(args.model)  # downloads pretrained COCO weights on first run (transfer learning)

    print(
        f"Starting training | epochs={args.epochs} imgsz={args.imgsz} "
        f"batch={args.batch} device={args.device}"
    )
    run_dir = PROJECT_ROOT / "training" / "runs" / args.name
    run_dir.mkdir(parents=True, exist_ok=True)
    if experiment_path:
        shutil.copy2(experiment_path, run_dir / "experiment.yaml")

    train_kwargs = {
        key: getattr(args, key)
        for key in TRAIN_OVERRIDE_KEYS - {"model", "data"}
        if getattr(args, key, None) is not None
    }
    train_kwargs.update({
        "data": str(args.data),
        "project": str(PROJECT_ROOT / "training" / "runs"),
        "name": args.name,
        "exist_ok": True,
        "plots": True,
    })
    model.train(**train_kwargs)

    # --- Validate on the val split right after training ---
    print("\nRunning validation...")
    best_weights = run_dir / "weights" / "best.pt"
    evaluation_model = YOLO(str(best_weights)) if best_weights.exists() else model
    metrics = evaluation_model.val(data=str(args.data), imgsz=args.imgsz, device=args.device, conf=args.conf)
    print(f"mAP50:    {metrics.box.map50:.4f}")
    print(f"mAP50-95: {metrics.box.map:.4f}")

    # --- Copy best weights to model/best.pt for the backend ---
    if best_weights.exists() and args.promote:
        MODEL_OUT_DIR.mkdir(parents=True, exist_ok=True)
        dest = MODEL_OUT_DIR / "best.pt"
        shutil.copy2(best_weights, dest)
        print(f"\nBest weights copied to: {dest}")
    elif best_weights.exists():
        print("\nRun completed without replacing model/best.pt. Re-run with --promote to deploy it.")
    else:
        print(f"\nWARNING: expected weights not found at {best_weights}")

    print(f"\nFull training run (weights, plots, confusion matrix) saved in: {run_dir}")


if __name__ == "__main__":
    main()
