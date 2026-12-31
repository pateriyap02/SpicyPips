"""Private Google user profiles stored with the local account database."""
from __future__ import annotations

from contextlib import contextmanager
import io
import os
from pathlib import Path
import sqlite3
import unicodedata
import warnings
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.db_migrations import migrate_database

MAX_UPLOAD = 2 * 1024 * 1024
MAX_STORED = 1024 * 1024
ALLOWED_INPUTS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}


def clean_display_name(value: str) -> str:
    value = unicodedata.normalize("NFC", value).strip()
    if not value or len(value) > 80 or any(unicodedata.category(char) in {"Cc", "Cs"} for char in value):
        raise ValueError("Use a display name of 1 to 80 characters without control characters.")
    return value


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("display_name")
    @classmethod
    def valid_name(cls, value):
        return clean_display_name(value)


def google_avatar_url(value) -> str | None:
    """Only allow Google's image host in the browser; the server never fetches it."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        if (parsed.scheme != "https" or parsed.username or parsed.password or
                parsed.port not in (None, 443) or
                not (host == "googleusercontent.com" or host.endswith(".googleusercontent.com"))):
            return None
        return value
    except ValueError:
        return None


class UserProfiles:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def database(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.path.parent, 0o700)
        migrate_database(self.path, "users")
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            yield db
            db.commit()
        finally:
            db.close()

    def get(self, identity):
        with self.database() as db:
            row = db.execute("SELECT * FROM google_profiles WHERE user_id=?", (identity["id"],)).fetchone()
        name = (row["display_name"] if row else None) or identity.get("display_name") or (identity.get("email") or "").split("@", 1)[0] or "My account"
        avatar_data = None
        if row and row["avatar"]:
            import base64
            avatar_data = "data:image/webp;base64," + base64.b64encode(row["avatar"]).decode("ascii")
        return {"display_name": name, "email": identity.get("email"), "provider": "Google",
                "google_avatar_url": google_avatar_url(identity.get("avatar_url")),
                "avatar_data": avatar_data, "updated_at": row["updated_at"] if row else None}

    def update_name(self, identity, name):
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        current = self.get(identity)
        with self.database() as db:
            db.execute("""INSERT INTO google_profiles(user_id,display_name,avatar,avatar_mime,created_at,updated_at)
                VALUES(?,?,NULL,NULL,?,?) ON CONFLICT(user_id) DO UPDATE SET display_name=excluded.display_name,updated_at=excluded.updated_at""",
                (identity["id"], name, now, now))
        return {**current, "display_name": name, "updated_at": now}

    def save_avatar(self, identity, image):
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        current = self.get(identity)
        with self.database() as db:
            db.execute("""INSERT INTO google_profiles(user_id,display_name,avatar,avatar_mime,created_at,updated_at)
                VALUES(?,?,?,'image/webp',?,?) ON CONFLICT(user_id) DO UPDATE SET avatar=excluded.avatar,avatar_mime=excluded.avatar_mime,updated_at=excluded.updated_at""",
                (identity["id"], current["display_name"], image, now, now))
        return {**current, "avatar_data": self._data_url(image), "updated_at": now}

    @staticmethod
    def _data_url(image):
        import base64
        return "data:image/webp;base64," + base64.b64encode(image).decode("ascii")

    def remove_avatar(self, identity):
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        with self.database() as db:
            db.execute("UPDATE google_profiles SET avatar=NULL,avatar_mime=NULL,updated_at=? WHERE user_id=?", (now, identity["id"]))
        return self.get(identity)


def _normalized_image(raw: bytes, content_type: str) -> bytes:
    expected = ALLOWED_INPUTS.get(content_type.split(";", 1)[0].strip().lower())
    if not expected:
        raise HTTPException(415, "Choose a JPEG, PNG, or WebP image.")
    if not raw or len(raw) > MAX_UPLOAD:
        raise HTTPException(413, "Choose an image no larger than 2 MB.")
    try:
        from PIL import Image, ImageOps
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw), formats=[expected]) as image:
                if image.format != expected or getattr(image, "n_frames", 1) != 1:
                    raise ValueError("Unsupported image encoding.")
                width, height = image.size
                if width < 1 or height < 1 or width > 4096 or height > 4096 or width * height > 4_000_000:
                    raise ValueError("Image dimensions exceed the 4 megapixel limit.")
                image.verify()
            with Image.open(io.BytesIO(raw), formats=[expected]) as image:
                image = ImageOps.exif_transpose(image)
                image.thumbnail((512, 512), Image.Resampling.LANCZOS)
                has_alpha = "A" in image.getbands() or "transparency" in image.info
                image = image.convert("RGBA" if has_alpha else "RGB")
                output = io.BytesIO()
                image.save(output, format="WEBP", quality=86, method=5)
                normalized = output.getvalue()
                if len(normalized) > MAX_STORED:
                    raise HTTPException(413, "The processed image is too large. Choose a smaller photo.")
                return normalized
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(400, "That image could not be validated. Choose a JPEG, PNG, or WebP photo.") from None


def install_user_profiles(app, profiles: UserProfiles):
    router = APIRouter(prefix="/api/user/profile")

    def identity(request):
        user = app.state.users.identity(request)
        if not user:
            raise HTTPException(401, "Sign in with Google to manage your profile.")
        if "google" not in user.get("providers", []) or not user.get("email_verified"):
            raise HTTPException(403, "A Google-verified account is required to manage this profile.")
        return user

    async def image_body(request: Request):
        chunks, total = [], 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_UPLOAD:
                raise HTTPException(413, "Choose an image no larger than 2 MB.")
            chunks.append(chunk)
        return _normalized_image(b"".join(chunks), request.headers.get("content-type", ""))

    @router.get("")
    def read_profile(request: Request):
        return profiles.get(identity(request))

    @router.patch("")
    def update_profile(value: ProfileUpdate, request: Request):
        return profiles.update_name(identity(request), value.display_name)

    @router.put("/avatar")
    async def upload_avatar(request: Request):
        user = identity(request)
        image = await image_body(request)
        return profiles.save_avatar(user, image)

    @router.delete("/avatar")
    def delete_avatar(request: Request):
        return profiles.remove_avatar(identity(request))

    app.include_router(router)
