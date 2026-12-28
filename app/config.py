import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")

INSTANCE_FOLDER = PROJECT_ROOT / "instance"
GENERATED_CERTIFICATES_FOLDER = PROJECT_ROOT / "generated_certificates"
PRIVATE_UPLOADS_FOLDER = PROJECT_ROOT / "private_uploads"
APPLICATION_UPLOADS_FOLDER = INSTANCE_FOLDER / "uploads"

for folder in (
    INSTANCE_FOLDER,
    GENERATED_CERTIFICATES_FOLDER,
    PRIVATE_UPLOADS_FOLDER,
    APPLICATION_UPLOADS_FOLDER,
):
    folder.mkdir(parents=True, exist_ok=True)


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{(INSTANCE_FOLDER / 'portal.db').as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    GENERATED_CERTIFICATES_FOLDER = str(GENERATED_CERTIFICATES_FOLDER)
    PRIVATE_UPLOADS_FOLDER = str(PRIVATE_UPLOADS_FOLDER)
    APPLICATION_UPLOADS_FOLDER = str(APPLICATION_UPLOADS_FOLDER)
