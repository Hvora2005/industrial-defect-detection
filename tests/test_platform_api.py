"""Unit tests for OptiQC Enterprise QMS core services (tracker, auth, analytics)."""

import datetime
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

# Keep tests away from the real database and signing key.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["OPTIQC_JWT_SECRET"] = "unit-test-secret"

from app.infrastructure.models import SessionLocal, User, init_enterprise_db
from app.services import auth
from app.services.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.services.platform import build_recommendations, classify_shift
from app.services.tracker import (
    ProductTracker,
    classify_steel_type,
    compute_iou,
    is_partial_detection,
)


class TestTrackerAndCV(unittest.TestCase):
    def test_iou_overlap(self):
        self.assertAlmostEqual(compute_iou((0, 0, 10, 10), (0, 0, 10, 10)), 1.0)
        self.assertAlmostEqual(compute_iou((0, 0, 10, 10), (20, 20, 30, 30)), 0.0)
        self.assertGreater(compute_iou((0, 0, 10, 10), (5, 0, 15, 10)), 0.3)

    def test_tracker_prevents_duplicate_ids_and_filters_roi(self):
        tracker = ProductTracker(iou_threshold=0.3)
        img = np.zeros((480, 640, 3), dtype=np.uint8)
        dets = [
            {"class_name": "book", "confidence": 82.0, "bbox": {"x1": 200, "y1": 150, "x2": 360, "y2": 320}},
            # Outside default ROI
            {"class_name": "mouse", "confidence": 75.0, "bbox": {"x1": 0, "y1": 0, "x2": 10, "y2": 10}},
        ]
        f1 = tracker.update(dets, img, save_snapshots=False)
        self.assertEqual(len(f1), 1)
        pid = f1[0]["product_id"]

        # Slight shift in next frame keeps the exact same Product ID
        dets2 = [{"class_name": "book", "confidence": 85.0, "bbox": {"x1": 206, "y1": 154, "x2": 366, "y2": 324}}]
        f2 = tracker.update(dets2, img, save_snapshots=False)
        self.assertEqual(f2[0]["product_id"], pid)
        self.assertFalse(f2[0]["is_new_track"])

    def test_partial_detection_rejection(self):
        self.assertTrue(is_partial_detection((0, 0, 10, 10), 640, 480))
        self.assertFalse(is_partial_detection((150, 120, 350, 300), 640, 480))

    def test_steel_shape_classification(self):
        blank = np.zeros((100, 100, 3), dtype=np.uint8)
        self.assertEqual(classify_steel_type(blank, 450, 60), "steel_rod")
        self.assertEqual(classify_steel_type(blank, 500, 110), "steel_pipe")
        self.assertEqual(classify_steel_type(blank, 220, 200), "steel_plate")


class TestAuthAndPlatform(unittest.TestCase):
    def test_password_hash_and_verify(self):
        hashed = hash_password("StrongPass!23")
        self.assertTrue(verify_password("StrongPass!23", hashed))
        self.assertFalse(verify_password("WrongPass", hashed))

    def test_token_roundtrip(self):
        token = create_access_token("alice", "supervisor", "Alice")
        payload = decode_access_token(token)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["sub"], "alice")
        self.assertEqual(payload["role"], "supervisor")
        self.assertIsNone(decode_access_token(token + "tamper"))

    def test_generated_signing_secret_is_random_and_persistent(self):
        self.addCleanup(auth._signing_secret.cache_clear)
        found = []
        for _ in range(2):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
                auth, "SECRETS_DIR", Path(tmp)
            ), mock.patch.dict(os.environ):
                del os.environ["OPTIQC_JWT_SECRET"]
                auth._signing_secret.cache_clear()
                first = auth._signing_secret()
                auth._signing_secret.cache_clear()
                self.assertEqual(auth._signing_secret(), first)
                found.append(first)
        self.assertEqual(len(found[0]), 64)
        self.assertNotEqual(found[0], found[1])

    def test_seeded_passwords_come_from_env_or_are_generated(self):
        init_enterprise_db()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            auth, "SECRETS_DIR", Path(tmp)
        ), mock.patch.dict(os.environ, {"OPTIQC_ADMIN_PASSWORD": "from-env"}):
            os.environ.pop("OPTIQC_SUPERVISOR_PASSWORD", None)
            os.environ.pop("OPTIQC_OPERATOR_PASSWORD", None)
            auth.seed_default_users()
            lines = (Path(tmp) / "initial_credentials.txt").read_text(encoding="utf-8").splitlines()

        generated = dict(line.split(": ", 1) for line in lines)
        self.assertEqual(set(generated), {"supervisor", "operator"})
        session = SessionLocal()
        self.addCleanup(session.close)
        hashes = {u.username: u.password_hash for u in session.query(User)}
        self.assertTrue(verify_password("from-env", hashes["admin"]))
        self.assertFalse(verify_password("Admin@123", hashes["admin"]))
        for username, password in generated.items():
            self.assertTrue(verify_password(password, hashes[username]))

    def test_shift_classification(self):
        self.assertEqual(classify_shift(datetime.datetime(2026, 12, 25, 8, 0)), "morning")
        self.assertEqual(classify_shift(datetime.datetime(2026, 12, 25, 16, 0)), "evening")
        self.assertEqual(classify_shift(datetime.datetime(2026, 12, 25, 23, 0)), "night")
        self.assertEqual(classify_shift(datetime.datetime(2026, 12, 25, 3, 0)), "night")

    def test_recommendations_engine(self):
        recs = build_recommendations(
            {"defect_rate": 32.0, "defect_distribution": {"scratches": 3, "crazing": 2}},
            [{"camera_code": "CAM-1", "status": "OFFLINE"}],
            quality_alerts=1,
        )
        titles = " ".join(r["title"] for r in recs)
        self.assertIn("Conveyor Belt", titles)
        self.assertIn("Machine 2", titles)
        self.assertIn("Camera Lens", titles)


if __name__ == "__main__":
    unittest.main()
