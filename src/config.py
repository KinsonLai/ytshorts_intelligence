"""Configuration loader with environment variable interpolation.

Reads config.yaml and resolves ${VAR} placeholders against
environment variables (loaded from .env via python-dotenv).
"""

import os
from pathlib import Path

import yaml

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def load_config() -> dict:
    """Load and parse config.yaml with environment variable substitution."""
    config_path = Path(__file__).parent.parent / "config.yaml"
    with open(config_path, "r") as handle:
        config = yaml.safe_load(handle)
    return _interpolate_env(config)


def ensure_dir(path: str) -> str:
    """Create a directory if it doesn't exist, return the path."""
    Path(path).mkdir(parents=True, exist_ok=True)
    return path


def _interpolate_env(obj):
    """Recursively replace ${VAR} placeholders with environment values."""
    if isinstance(obj, dict):
        return {key: _interpolate_env(val) for key, val in obj.items()}
    if isinstance(obj, list):
        return [_interpolate_env(item) for item in obj]
    if isinstance(obj, str) and obj.startswith("${") and obj.endswith("}"):
        return os.environ.get(obj[2:-1], "")
    return obj
