"""Application configuration loaded from environment variables."""

from datetime import datetime
from functools import lru_cache

import pytz
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings."""

    GEMINI_API_KEY: str
    WAHA_API_URL: str = "http://localhost:3000"
    WAHA_API_KEY: str = ""
    WAHA_SESSION: str = "default"
    DATABASE_URL: str = "sqlite:///./asisten.db"
    TIMEZONE: str = "Asia/Jakarta"
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()


settings = get_settings()


def get_timezone() -> pytz.BaseTzInfo:
    """Return configured pytz timezone (defaults to Asia/Jakarta)."""
    return pytz.timezone(settings.TIMEZONE)


def now_wib() -> datetime:
    """Return current timezone-aware datetime in configured timezone."""
    return datetime.now(get_timezone())


def ensure_wib(dt: datetime) -> datetime:
    """Normalize a naive or aware datetime to the configured WIB timezone."""
    tz = get_timezone()
    if dt.tzinfo is None:
        return tz.localize(dt)
    return dt.astimezone(tz)


_INDONESIAN_DAYS = (
    "Senin",
    "Selasa",
    "Rabu",
    "Kamis",
    "Jumat",
    "Sabtu",
    "Minggu",
)

_INDONESIAN_MONTHS = (
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
)


def format_wib_day_time(dt: datetime) -> str:
    """Format datetime as '<Hari> <HH>.<MM> WIB' (e.g., 'Kamis 16.00 WIB')."""
    wib_dt = ensure_wib(dt)
    day_name = _INDONESIAN_DAYS[wib_dt.weekday()]
    return f"{day_name} {wib_dt.strftime('%H.%M')} WIB"


def format_wib_full(dt: datetime) -> str:
    """Format datetime as '<Hari>, <DD> <Bulan> <YYYY> <HH>.<MM> WIB'."""
    wib_dt = ensure_wib(dt)
    day_name = _INDONESIAN_DAYS[wib_dt.weekday()]
    month_name = _INDONESIAN_MONTHS[wib_dt.month - 1]
    return f"{day_name}, {wib_dt.day} {month_name} {wib_dt.year} {wib_dt.strftime('%H.%M')} WIB"