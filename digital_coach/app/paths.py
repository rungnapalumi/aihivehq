from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = APP_ROOT / "app" / "static"
TEMPLATE_DIR = APP_ROOT / "app" / "templates"
LOCAL_DATA_DIR = APP_ROOT / ".local"