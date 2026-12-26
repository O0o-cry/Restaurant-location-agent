"""启动 FastAPI 服务：python scripts/run_api.py [--port 8080]"""

from __future__ import annotations

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import uvicorn  # noqa: E402

from restaurant_roi.api.app import create_app  # noqa: E402
from restaurant_roi.config import get_settings  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="启动餐饮加盟投资测算 Agent API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    if args.reload:
        uvicorn.run(
            "restaurant_roi.api.app:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            reload=True,
            reload_dirs=[str(SRC)],
        )
        return
    app = create_app(settings)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
