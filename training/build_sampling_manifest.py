"""Create, but never automatically use, a class-aware training image manifest."""

import argparse
import hashlib
import math
from collections import Counter
from pathlib import Path

from evaluate_detector import CLASS_NAMES, DATASET_ROOT


def parse_factors(values):
    factors = {}
    for value in values:
        name, factor = value.split("=", 1)
        if name not in CLASS_NAMES or float(factor) < 1:
            raise argparse.ArgumentTypeError("Use known class names with factors >= 1, e.g. crazing=1.25")
        factors[CLASS_NAMES.index(name)] = float(factor)
    return factors


def main():
    parser = argparse.ArgumentParser(description="Build a repeatable train-only sampling manifest")
    parser.add_argument("--factor", action="append", default=[], help="Repeat factor, e.g. --factor crazing=1.25")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--write", action="store_true", help="Write the manifest; otherwise print its proposed composition.")
    args = parser.parse_args()
    factors = parse_factors(args.factor)
    paths, repeats = [], Counter()
    for image_path in sorted((DATASET_ROOT / "images" / "train").glob("*")):
        labels = [int(line.split()[0]) for line in (DATASET_ROOT / "labels" / "train" / f"{image_path.stem}.txt").read_text().splitlines()]
        requested = max([1, *[factors.get(class_id, 1) for class_id in labels]])
        whole, fractional = divmod(requested, 1)
        # Stable fractional sampling avoids turning a mild 1.25x factor into a
        # 2x repeat. The decision is deterministic for reproducible manifests.
        repeat = int(whole)
        if fractional and int(hashlib.sha256(image_path.name.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF < fractional:
            repeat += 1
        paths.extend([str(image_path.resolve())] * repeat); repeats[repeat] += 1
    print(f"Images in source: {sum(repeats.values())}; manifest entries: {len(paths)}; repeat distribution: {dict(repeats)}")
    if not args.write:
        print("Dry run: no manifest written."); return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists(): raise SystemExit(f"Refusing to overwrite: {args.output}")
    args.output.write_text("\n".join(paths) + "\n", encoding="utf-8")
    print(f"Wrote train-only manifest: {args.output}")


if __name__ == "__main__":
    main()
