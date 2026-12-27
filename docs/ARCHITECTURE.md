# OptiQC Enterprise AI Quality Management Platform — Architecture & API Reference

## Design Decisions

1. **Clean Architecture (additive, zero rewrite):**
   All existing modules (`backend/main.py`, `detector.py`, `database.py`, `reports.py`, `config.py`) and legacy endpoints (`/detect`, `/upload`, `/monitor`, `/dashboard`, `/stats`, `/history`, `/trend`, `/export/csv`, `/export/pdf`) remain fully backward-compatible. New enterprise capabilities live in loosely coupled layers:
   - `backend/app/domain/` — Enums (`ProductCategory`, `SteelType`, `DefectSeverity`, `UserRole`, `WarehouseState`, `ShiftName`) and Pydantic v2 validation schemas.
   - `backend/app/infrastructure/` — SQLAlchemy ORM models sharing the platform engine (`DATABASE_URL` env var ready for PostgreSQL).
   - `backend/app/services/` — Reusable business logic: `tracker.py` (IoU/centroid multi-object tracking, ROI filtering, partial-box rejection, orientation, steel-shape classification, snapshots), `auth.py` (salted `scrypt` + HMAC bearer tokens), `platform.py` (audit logs, alerts, shift analytics, AI recommendations, CSV exports).
   - `backend/app/api/v1/router.py` — Versioned REST endpoints mounted at `/api/v1`.

2. **Swappable Computer Vision Models:**
   - General Product Detection: `yolo11m.pt` (640px, CPU ~0.66s)
   - Rust / Corrosion Segmentation: `model/rust_corrosion.pt` (640px, CPU ~0.15s)
   - Steel Surface Defects: `model/best.pt` (NEU-DET, calibrated default `conf=0.35`, `F1=0.716`)
   - Steel Shape Classification: `classify_steel_type()` in `app/services/tracker.py` uses geometric aspect/circularity rules behind a single interface so a fine-tuned steel-type model can replace it without touching any DB/API code.

3. **Default Grey & White Enterprise Theme:**
   `frontend/tokens.css` defaults to neutral corporate grey & white (`#f3f4f6` canvas, `#ffffff` cards, `#334155` slate accent) matching Oracle Fusion / SAP Fiori patterns, with Dark mode available via toggle or `T`.

## Default RBAC Development Accounts

Created on first start, when the users table is empty:

| Role | Username | Password Env Variable |
|---|---|---|
| Admin | `admin` | `OPTIQC_ADMIN_PASSWORD` |
| Supervisor | `supervisor` | `OPTIQC_SUPERVISOR_PASSWORD` |
| Operator | `operator` | `OPTIQC_OPERATOR_PASSWORD` |

Any password left unset is randomly generated and written to
`.secrets/initial_credentials.txt` (git-ignored). These variables have no effect
on accounts that already exist.

Tokens are signed with `OPTIQC_JWT_SECRET`, or with a random key saved to
`.secrets/jwt_secret` if it is unset. Set `OPTIQC_JWT_SECRET` and `DATABASE_URL`
(PostgreSQL) in production.

## Key `/api/v1` Endpoints

Interactive OpenAPI docs are available live at **`/docs`**.

- **Auth & RBAC:** `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `GET /api/v1/users`, `POST /api/v1/users`
- **Categories:** `GET /api/v1/categories`
- **Products:** `GET /api/v1/products`, `POST /api/v1/products`, `GET /api/v1/products/stats`, `GET /api/v1/products/{id}`, `PATCH /api/v1/products/{id}`, `GET /api/v1/products/{id}/history`, `DELETE /api/v1/products/{id}`, `GET /api/v1/products/export/csv`
- **Steel Inspection:** `GET /api/v1/steel`, `POST /api/v1/steel`, `POST /api/v1/steel/detect`, `GET /api/v1/steel/analytics`, `GET /api/v1/steel/history`, `GET /api/v1/steel/search`, `GET /api/v1/steel/export/csv`
- **Batches:** `GET /api/v1/batches`, `POST /api/v1/batches`, `POST /api/v1/batches/{id}/assign`, `POST /api/v1/batches/{id}/complete`, `GET /api/v1/batches/{id}/export`
- **Review Queue:** `GET /api/v1/review-queue`, `POST /api/v1/review-queue/{id}/decide`
- **Hierarchy & Cameras:** `GET/POST /api/v1/factories`, `GET/POST /api/v1/lines`, `GET/POST /api/v1/cameras`, `POST /api/v1/cameras/{code}/heartbeat`
- **Analytics & AI:** `GET /api/v1/analytics/shifts`, `GET /api/v1/analytics/production`, `GET /api/v1/analytics/recommendations`
- **Alerts & Audit:** `GET /api/v1/alerts`, `POST /api/v1/alerts/{id}/ack`, `GET /api/v1/audit-logs`
- **WMS & ERP:** `GET/POST /api/v1/wms/movements`, `GET /api/v1/wms/barcode/{code}`, `GET /api/v1/erp/export/qc-events`
