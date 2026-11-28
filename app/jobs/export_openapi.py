"""导出 OpenAPI 规范到文件。

用法（容器内）：
    python -m app.jobs.export_openapi --out /out/openapi.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.main import app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="导出 OpenAPI 规范")
    parser.add_argument("--out", default="openapi.json")
    args = parser.parse_args(argv)

    spec = app.openapi()
    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {target} ({len(spec.get('paths', {}))} paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
