"""Create an auditable *copy* of training data with exact duplicate YOLO boxes removed.

The source dataset is never modified. Dry-run is the default. ``--apply``
creates a copied/hard-linked train split and a YAML that retains the original
validation and test paths, so it cannot silently change evaluation membership.
"""

import argparse
import csv
import os
import shutil
from collections import Counter
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = PROJECT_ROOT / "dataset"
DEFAULT_OUTPUT = PROJECT_ROOT / "dataset_cleaned_train_only"


def parse_args():
    parser = argparse.ArgumentParser(description="Build a separate, training-only deduplicated YOLO dataset")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--apply", action="store_true", help="Write the copied training split; otherwise only report.")
    parser.add_argument("--copy-images", action="store_true", help="Copy images instead of attempting hard links.")
    return parser.parse_args()


def duplicate_lines(label_path):
    lines = [line.strip() for line in label_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    counts = Counter(lines)
    cleaned = list(dict.fromkeys(lines))  # preserves annotation order
    duplicates = [{"line": line, "count": count, "removed": count - 1} for line, count in counts.items() if count > 1]
    return lines, cleaned, duplicates


def link_or_copy(source, target, copy_images):
    target.parent.mkdir(parents=True, exist_ok=True)
    if copy_images:
        shutil.copy2(source, target)
        return "copied"
    try:
        os.link(source, target)
        return "hard_linked"
    except OSError:
        shutil.copy2(source, target)
        return "copied_fallback"


def main():
    args = parse_args()
    source = args.source.resolve()
    output = args.output.resolve()
    labels_dir = source / "labels" / "train"
    images_dir = source / "images" / "train"
    if not labels_dir.exists() or not images_dir.exists():
        raise SystemExit("Source must contain images/train and labels/train")

    changes = []
    for label_path in sorted(labels_dir.glob("*.txt")):
        original, cleaned, duplicates = duplicate_lines(label_path)
        if duplicates:
            for duplicate in duplicates:
                changes.append({
                    "label_file": label_path.name, "duplicate_box": duplicate["line"],
                    "occurrences_in_source": duplicate["count"], "boxes_removed": duplicate["removed"],
                })

    report_dir = output / "reports"
    print(f"Source: {source}\nOutput: {output}\nMode: {'APPLY' if args.apply else 'DRY RUN'}")
    print(f"Exact duplicate boxes proposed for removal from copied training labels: {sum(x['boxes_removed'] for x in changes)}")
    for change in changes:
        print(f"  {change['label_file']}: {change['duplicate_box']} (remove {change['boxes_removed']})")
    if not args.apply:
        print("No files written. Re-run with --apply to create the separate cleaned training copy.")
        return

    if output.exists() and any(output.iterdir()):
        raise SystemExit(f"Refusing to overwrite non-empty output directory: {output}")
    report_dir.mkdir(parents=True, exist_ok=True)
    link_modes = Counter()
    for image_path in sorted(images_dir.glob("*")):
        link_modes[link_or_copy(image_path, output / "images" / "train" / image_path.name, args.copy_images)] += 1
        label_path = labels_dir / f"{image_path.stem}.txt"
        if not label_path.exists():
            raise SystemExit(f"Missing source label: {label_path}")
        _, cleaned, _ = duplicate_lines(label_path)
        (output / "labels" / "train").mkdir(parents=True, exist_ok=True)
        (output / "labels" / "train" / label_path.name).write_text("\n".join(cleaned) + "\n", encoding="utf-8")

    source_data = yaml.safe_load((source / "data.yaml").read_text(encoding="utf-8"))
    cleaned_data = dict(source_data)
    cleaned_data["path"] = str(source)
    cleaned_data["train"] = str((output / "images" / "train").resolve())
    cleaned_data["val"] = str((source / "images" / "val").resolve())
    cleaned_data["test"] = str((source / "images" / "test").resolve())
    (output / "data_train_cleaned.yaml").write_text(yaml.safe_dump(cleaned_data, sort_keys=False), encoding="utf-8")
    with (report_dir / "duplicate_box_changes.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["label_file", "duplicate_box", "occurrences_in_source", "boxes_removed"])
        writer.writeheader()
        writer.writerows(changes)
    (report_dir / "change_log.md").write_text(
        "# Training-copy deduplication log\n\n"
        f"- Source dataset (unchanged): `{source}`\n"
        f"- Copied training labels with exact duplicate boxes removed: `{output / 'labels' / 'train'}`\n"
        f"- Validation and test paths retained from source without edits.\n"
        f"- Removed exact duplicate training boxes: {sum(x['boxes_removed'] for x in changes)}\n"
        f"- Image handling: {dict(link_modes)}\n"
        "- Known duplicate validation images were deliberately retained and are not part of this training-only copy.\n",
        encoding="utf-8",
    )
    print(f"Wrote manifest: {output / 'data_train_cleaned.yaml'}")


if __name__ == "__main__":
    main()
