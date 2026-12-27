"""Download the CC-BY-4.0 GC10-DET steel surface defect dataset (YOLO format)
from Hugging Face (`dronefreak/GC10-DET`) into `dataset_gc10/`.

2,300 images + 2,300 YOLO labels across 10 steel defect classes:
crease, crescent_gap, inclusion, oil_spot, punching_hole, rolled_pit,
silk_spot, waist_folding, water_spot, welding_line.

Usage:
    venv\\Scripts\\python.exe training\\download_gc10_det.py
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

REPO_ID = "dronefreak/GC10-DET"
API_URL = f"https://huggingface.co/api/datasets/{REPO_ID}"
RAW_BASE = f"https://huggingface.co/datasets/{REPO_ID}/resolve/main/"
OUT_DIR = Path(__file__).resolve().parent.parent / "dataset_gc10"
MAX_WORKERS = 3
MAX_RETRIES = 4


def fetch_file_list() -> list[str]:
    req = urllib.request.urlopen(API_URL, timeout=30)
    data = json.loads(req.read().decode("utf-8"))
    files = []
    for item in data.get("siblings", []):
        name = item.get("rfilename", "")
        if name.startswith("data/") and (
            name.endswith((".jpg", ".jpeg", ".png", ".txt", ".yaml"))
        ):
            files.append(name)
    return files


def download_one(rel_path: str) -> tuple[str, bool, str]:
    dest = OUT_DIR / rel_path.removeprefix("data/")
    if dest.exists() and dest.stat().st_size > 0:
        return rel_path, True, "skipped"
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = RAW_BASE + rel_path
    for attempt in range(MAX_RETRIES):
        try:
            urllib.request.urlretrieve(url, dest)
            return rel_path, True, "downloaded"
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < MAX_RETRIES - 1:
                retry_after = exc.headers.get("Retry-After")
                wait_s = int(retry_after) if retry_after and retry_after.isdigit() else 10 * (attempt + 1)
                time.sleep(min(wait_s, 60))
                continue
            return rel_path, False, str(exc)
        except Exception as exc:
            if attempt < MAX_RETRIES - 1:
                time.sleep(2 * (attempt + 1))
                continue
            return rel_path, False, str(exc)
    return rel_path, False, "max retries exceeded"


def write_yaml() -> Path:
    yaml_path = OUT_DIR / "data.yaml"
    yaml_text = (
        f"path: {OUT_DIR.as_posix()}\n"
        "train: images/train\n"
        "val: images/valid\n"
        "test: images/test\n\n"
        "nc: 10\n"
        "names:\n"
        "  0: crease\n"
        "  1: crescent_gap\n"
        "  2: inclusion\n"
        "  3: oil_spot\n"
        "  4: punching_hole\n"
        "  5: rolled_pit\n"
        "  6: silk_spot\n"
        "  7: waist_folding\n"
        "  8: water_spot\n"
        "  9: welding_line\n"
    )
    yaml_path.write_text(yaml_text, encoding="utf-8")
    return yaml_path


def main() -> int:
    print(f"Fetching file index from {REPO_ID}...")
    files = fetch_file_list()
    print(f"Found {len(files)} dataset files. Downloading to {OUT_DIR}...")

    downloaded = 0
    skipped = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(download_one, f): f for f in files}
        for i, fut in enumerate(as_completed(futures), start=1):
            rel_path, ok, status = fut.result()
            if not ok:
                failed += 1
                print(f"[FAIL] {rel_path}: {status}", file=sys.stderr)
            elif status == "skipped":
                skipped += 1
            else:
                downloaded += 1
            if i % 400 == 0 or i == len(files):
                print(f"  Progress: {i}/{len(files)} (new={downloaded}, skipped={skipped}, failed={failed})")

    yaml_path = write_yaml()
    print(f"Done. Wrote {yaml_path}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
