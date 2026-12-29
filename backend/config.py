"""Settings come from the environment first, then from backend/.env."""
import os
from pathlib import Path

from dotenv import dotenv_values

ENV_FILE = Path(__file__).with_name(".env")


def setting(name, default=""):
    value = os.getenv(name)
    if value is None:
        value = dotenv_values(ENV_FILE, interpolate=False).get(name)
    return (value or "").strip() or default


def number(name, default):
    value = setting(name, str(default))
    if not value.isdigit():
        raise ValueError(f"{name} must be a whole number")
    return int(value)
