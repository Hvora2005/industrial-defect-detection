# Dataset-quality audit — 29 October 2026

This is an observation log. It does not modify the original dataset.

## Confirmed exact duplicate boxes

| Split | File | Repeated YOLO row | Extra occurrences |
| --- | --- | --- | ---: |
| Train | `labels/train/patches_198.txt` | `2 0.895000 0.565000 0.210000 0.450000` | 1 |
| Validation | `labels/val/crazing_120.txt` | `0 0.295000 0.567500 0.580000 0.325000` | 1 |
| Validation | `labels/val/inclusion_62.txt` | `1 0.245000 0.542500 0.100000 0.315000` | 1 |

Only the train duplicate is a candidate for the separate cleaned training copy.
The validation labels remain untouched for all primary comparisons. If a
corrected validation analysis is ever required, it must use an explicitly
versioned secondary split and report results beside the original-split result.

## Confirmed duplicate validation image

`images/val/patches_101.jpg` and `images/val/patches_105.jpg` are byte-identical:

`SHA-256 4d2de82731b86cdbc7a66f2a9bfb01074bb4cb65e47bccf06b66470d53857071`

They are retained in the primary validation split. This can modestly bias
validation estimates and should be disclosed in future reports; neither image
should be silently removed.

## Proposed correction process

1. Run `training/clean_training_dataset.py` in dry-run mode and review output.
2. Run it with `--apply` only to create a separate train-only data copy.
3. Keep the original `dataset/` directory as the primary benchmark source.
4. Treat train-copy deduplication as a separately named experiment; compare it
   against the original training data on the unchanged original validation set.
