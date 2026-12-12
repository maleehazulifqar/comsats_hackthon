import os
from datetime import timedelta

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "sqlite:///" + os.path.join(BASE_DIR, "university.db")
)


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    JWT_SECRET = os.environ.get("JWT_SECRET", "dev-jwt-change-me")
    JWT_EXPIRES = timedelta(hours=8)
    SQLALCHEMY_DATABASE_URI = DATABASE_URL
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # SQLite par concurrent writes ke liye timeout. Postgres (Supabase) par alag options.
    SQLALCHEMY_ENGINE_OPTIONS = (
        {"connect_args": {"timeout": 30}}
        if DATABASE_URL.startswith("sqlite")
        else {"pool_pre_ping": True}
    )
    SEMESTER = 3
    MAX_CREDIT_HOURS = 18
    SLOT_SIZE = 4              # 4 students ka ek registration slot
    SLOT_GAP_MINUTES = 5       # har agla slot 5 minute baad khulta hai
    COURSE_CACHE_SECONDS = 5   # course list cache
    EXAM_GRACE_SECONDS = 0
