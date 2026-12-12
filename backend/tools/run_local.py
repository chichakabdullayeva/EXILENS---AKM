"""Start the EXILENS API (and the built React app) on loopback for local development.

    .venv\\Scripts\\python.exe tools\\run_local.py [--port 8000] [--reload]

Defaults are development-only and never used in production images:
  * SQLite file under backend/var/ (override with DATABASE_URL, e.g. a local PostgreSQL 17)
  * EXILENS_SECURE_COOKIES=0 so the session cookie works over http://127.0.0.1
  * EXILENS_FRONTEND_DIST=../frontend/dist when that build exists
The server binds to 127.0.0.1 only.
"""
import argparse
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.getenv("EXILENS_API_PORT", "8000")))
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    (ROOT / "var").mkdir(exist_ok=True)
    os.environ.setdefault("DATABASE_URL", f"sqlite:///{(ROOT / 'var' / 'exilens-local.db').as_posix()}")
    os.environ.setdefault("EXILENS_SECURE_COOKIES", "0")
    os.environ.setdefault("TARGET_DOMAIN", "acme-demo.example")
    dist = ROOT.parent / "frontend" / "dist"
    if (dist / "index.html").is_file():
        os.environ.setdefault("EXILENS_FRONTEND_DIST", str(dist))
    os.environ.setdefault("EXILENS_ALLOWED_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    import uvicorn

    print(f"EXILENS local: http://127.0.0.1:{args.port}  (API docs: /api/v1/docs)", flush=True)
    uvicorn.run("api.main:app", host="127.0.0.1", port=args.port, reload=args.reload, proxy_headers=False,
                server_header=False, log_level="info")


if __name__ == "__main__":
    main()
