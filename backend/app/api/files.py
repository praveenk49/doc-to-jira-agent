import re
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile

from app.config import get_settings
from app.parsing.extractors import SUPPORTED_EXTENSIONS

router = APIRouter(prefix="/api/files", tags=["files"])

FILE_ID = re.compile(r"^[0-9a-f]{32}$")


def _safe_name(name: str) -> str:
    name = Path(name or "document").name
    name = re.sub(r"[^\w.\- ()]+", "_", name).strip(" .")
    return name[:120] or "document"


def stored_file(file_id: str) -> Path:
    """Path of an uploaded file, or 404."""
    if not FILE_ID.match(file_id):
        raise HTTPException(404, "Unknown file")
    folder = get_settings().upload_dir / file_id
    files = list(folder.iterdir()) if folder.is_dir() else []
    if len(files) != 1:
        raise HTTPException(404, "Unknown file")
    return files[0]


@router.post("")
async def upload(file: UploadFile) -> dict:
    s = get_settings()
    name = _safe_name(file.filename or "")
    ext = Path(name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(415, f"Unsupported file type {ext or '(none)'}. Allowed: "
                                 f"{', '.join(sorted(SUPPORTED_EXTENSIONS))}")

    limit = s.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {s.max_upload_mb} MB")
    if not data:
        raise HTTPException(400, "File is empty")

    file_id = uuid.uuid4().hex
    folder = s.upload_dir / file_id
    folder.mkdir(parents=True)
    (folder / name).write_bytes(data)
    return {"file_id": file_id, "file_name": name, "size": len(data)}
