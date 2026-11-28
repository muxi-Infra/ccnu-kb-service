import json
from pathlib import Path

from app.core.config import get_settings


def latest_payload(root: Path | None = None) -> dict | None:
    kb_root = (root or Path(get_settings().data_root)) / "ccnu_kb"
    latest = kb_root / "LATEST.json"
    if not latest.exists():
        return None
    return json.loads(latest.read_text(encoding="utf-8"))


def resolve_delivery_dir(root: Path | None = None) -> Path:
    """解析当前交付目录。

    LATEST.json 里的 delivery_dir 可能是别的机器上的绝对路径，
    解析失败时回退到 `<data_root>/ccnu_kb/releases/<run_id>/05_delivery`。
    """
    kb_root = (root or Path(get_settings().data_root)) / "ccnu_kb"
    payload = latest_payload(root)
    if payload is None:
        return kb_root

    candidate = Path(payload.get("delivery_dir") or "")
    if candidate.is_absolute() and candidate.exists():
        return candidate
    return kb_root / "releases" / payload.get("run_id", "") / "05_delivery"
