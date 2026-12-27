from pathlib import Path
from uuid import uuid4

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def verify_upload(storage):
    if not storage or not storage.filename:
        return None
    filename = storage.filename
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ValueError("Only PDF, JPG, JPEG, and PNG files are allowed.")
    storage.stream.seek(0)
    header = storage.stream.read(16)
    storage.stream.seek(0)
    if header.startswith(b"%PDF-"):
        expected = "application/pdf"
    elif header.startswith(b"\xff\xd8\xff"):
        expected = "image/jpeg"
    elif header.startswith(b"\x89PNG\r\n\x1a\n"):
        expected = "image/png"
    else:
        raise ValueError("The file header does not match a valid PDF, JPG, JPEG, or PNG file.")
    storage.stream.seek(0, 2)
    size = storage.stream.tell()
    storage.stream.seek(0)
    if size > MAX_UPLOAD_BYTES:
        raise ValueError("Each proof file must be 5 MB or smaller.")
    return suffix, expected


def save_application_upload(storage, upload_folder):
    verified = verify_upload(storage)
    if verified is None:
        return None
    suffix, mime_type = verified
    folder = Path(upload_folder)
    folder.mkdir(parents=True, exist_ok=True)
    stored_filename = f"{uuid4().hex}{suffix}"
    storage.save(folder / stored_filename)
    return storage.filename, stored_filename, mime_type
