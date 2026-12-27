"""Lightweight RBAC authentication service using Python stdlib only.

Uses salted `scrypt` password hashing and HMAC-SHA256 signed bearer tokens.
No plaintext credentials or external auth libraries required.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import Depends, HTTPException, Header

from app.domain.enums import UserRole
from app.infrastructure.models import SessionLocal, User

# Git-ignored and never served over HTTP (unlike anything under frontend/).
SECRETS_DIR = Path(__file__).resolve().parents[3] / ".secrets"
TOKEN_TTL_SECONDS = 8 * 3600


@lru_cache(maxsize=1)
def _signing_secret() -> bytes:
    """Token-signing key: OPTIQC_JWT_SECRET, else a random key created on first use."""
    configured = os.getenv("OPTIQC_JWT_SECRET")
    if configured:
        return configured.encode("utf-8")

    path = SECRETS_DIR / "jwt_secret"
    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as fh:
            fh.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    secret = path.read_text(encoding="utf-8").strip()
    if not secret:
        raise RuntimeError(f"{path} is empty. Delete it to generate a new signing key.")
    return secret.encode("utf-8")


def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=bytes.fromhex(salt_hex),
        n=2**14,
        r=8,
        p=1,
    )
    return f"scrypt${salt_hex}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, expected_hex = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        actual = hash_password(password, salt=salt_hex)
        return hmac.compare_digest(actual, stored_hash)
    except ValueError:
        return False


def create_access_token(username: str, role: str, full_name: str) -> str:
    payload = {
        "sub": username,
        "role": role,
        "name": full_name,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    body = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).rstrip(b"=")
    sig = hmac.new(_signing_secret(), body,hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=")
    return f"{body.decode()}.{sig_b64.decode()}"


def decode_access_token(token: str) -> Optional[dict]:
    key = _signing_secret()
    try:
        body_str, sig_str = token.split(".", 1)
        expected_sig = hmac.new(key,body_str.encode("utf-8"), hashlib.sha256).digest()
        actual_sig = base64.urlsafe_b64decode(sig_str + "=" * (-len(sig_str) % 4))
        if not hmac.compare_digest(expected_sig, actual_sig):
            return None
        payload = json.loads(base64.urlsafe_b64decode(body_str + "=" * (-len(body_str) % 4)).decode("utf-8"))
        if payload.get("exp", 0) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def seed_default_users() -> None:
    """Creates initial RBAC accounts only when the users table is empty.

    Passwords come from the environment; any that are unset are generated and
    written to .secrets/initial_credentials.txt.
    """
    defaults = [
        ("admin", "Platform Administrator", UserRole.ADMIN.value, "OPTIQC_ADMIN_PASSWORD"),
        ("supervisor", "QA Shift Supervisor", UserRole.SUPERVISOR.value, "OPTIQC_SUPERVISOR_PASSWORD"),
        ("operator", "Line-01 Operator", UserRole.OPERATOR.value, "OPTIQC_OPERATOR_PASSWORD"),
    ]
    session = SessionLocal()
    try:
        if session.query(User).count() == 0:
            generated = []
            for username, full_name, role, env_var in defaults:
                pw = os.getenv(env_var)
                if not pw:
                    pw = secrets.token_urlsafe(12)
                    generated.append(f"{username}: {pw}")
                session.add(
                    User(
                        username=username,
                        full_name=full_name,
                        role=role,
                        password_hash=hash_password(pw),
                    )
                )
            if generated:
                # Saved before the commit so a failed write can't lock everyone out.
                SECRETS_DIR.mkdir(parents=True, exist_ok=True)
                path = SECRETS_DIR / "initial_credentials.txt"
                path.write_text("\n".join(generated) + "\n", encoding="utf-8")
                print(f"Generated initial account passwords: {path}")
            session.commit()
    finally:
        session.close()


def get_optional_user(authorization: Optional[str] = Header(default=None)) -> dict:
    """Permissive identity resolver so existing LAN dev workflows stay usable."""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        payload = decode_access_token(token)
        if payload:
            return {"username": payload["sub"], "role": payload["role"], "name": payload.get("name", payload["sub"])}
    return {"username": "anonymous", "role": UserRole.OPERATOR.value, "name": "Anonymous Operator"}


def require_roles(*allowed_roles: UserRole):
    allowed = {r.value for r in allowed_roles}

    def dependency(authorization: Optional[str] = Header(default=None)) -> dict:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Authentication token required.")
        token = authorization.split(" ", 1)[1].strip()
        payload = decode_access_token(token)
        if not payload:
            raise HTTPException(status_code=401, detail="Invalid or expired token.")
        if payload.get("role") not in allowed:
            raise HTTPException(status_code=403, detail=f"Requires role: {', '.join(sorted(allowed))}.")
        return {"username": payload["sub"], "role": payload["role"], "name": payload.get("name", payload["sub"])}

    return dependency
