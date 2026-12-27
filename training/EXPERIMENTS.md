# Reproducible detection experiments

The dataset directory is input-only. Training and validation images, labels,
and split membership must not be changed by an experiment.

| ID | Purpose | Status |
| --- | --- | --- |
| Baseline | Existing `neu_det_run`: YOLO11n, 256 px, 60 epochs | measured |
| `01_conservative_320` | Higher resolution and restrained, surface-realistic augmentation | ready to run |

Run the first improvement experiment:

```powershell
venv\Scripts\python.exe training\train.py --experiment training\experiments\01_conservative_320.yaml
```

It writes all weights, plots, Ultralytics arguments, and an immutable copy of
the experiment YAML to `training/runs/exp01_conservative_320/`. It does not
replace the deployed `model/best.pt`. After reviewing validation results,
promote only a selected run:

```powershell
venv\Scripts\python.exe training\train.py --experiment training\experiments\01_conservative_320.yaml --promote
```

Use the error analyser on validation while selecting an experiment. Use the
test split once only after selecting a frozen model and operating threshold.

```powershell
venv\Scripts\python.exe training\evaluate_detector.py --model training\runs\exp01_conservative_320\weights\best.pt --split val --imgsz 320 --conf 0.25 --save-failures --out training\reports\exp01_val_320
```

The generated `summary.json`, `per_class_operating_metrics.csv`,
`confusion_matrix.csv`, `false_positives.csv`, `false_negatives.csv`, and
optional failure images are model outputs. Precision/recall in the per-class
CSV are at the stated confidence and IoU thresholds; mAP should be taken from
Ultralytics validation output.

## Deferred data-quality and calibration tools

Do not run these while another CPU training job is active. The cleaner is dry
run by default and never edits `dataset/`.

```powershell
venv\Scripts\python.exe training\clean_training_dataset.py
venv\Scripts\python.exe training\clean_training_dataset.py --apply
```

After a model is frozen, sweep thresholds on validation only:

```powershell
venv\Scripts\python.exe training\sweep_thresholds.py --model training\runs\exp01_conservative_320\weights\best.pt --imgsz 320 --out training\reports\exp01_threshold_sweep
```

Create annotated difficult-example evidence, again on validation only:

```powershell
venv\Scripts\python.exe training\analyze_difficult_examples.py --model training\runs\exp01_conservative_320\weights\best.pt --imgsz 320 --operating-conf 0.25 --out training\reports\exp01_difficult_examples
```

`build_sampling_manifest.py` supports a later, separately configured
class-aware experiment. It only creates a repeatable train-image list and is
not evidence that oversampling is appropriate for this dataset.
