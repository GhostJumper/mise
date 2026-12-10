"""Start or stop the Tab-Rezept server."""

import argparse
import hashlib
import tempfile
import time
from pathlib import Path

import uvicorn

RUN_DIR = Path(__file__).resolve().parent.parent / ".tab-recipe"
STOP_TIMEOUT = 10


def _start(host: str, port: int, prefix: str) -> None:
    started = time.time_ns()
    requests: list[Path] = []

    async def check_for_stop() -> None:
        for request in RUN_DIR.glob(f"{prefix}*"):
            try:
                # A request left behind by an earlier instance must not stop a restart.
                if request.stat().st_mtime_ns >= started:
                    requests.append(request)
            except FileNotFoundError:
                continue  # The stop command may have timed out and removed its request.
        if requests:
            server.should_exit = True

    config = uvicorn.Config(
        "tab_recipe.app:create_app", factory=True, host=host, port=port,
        callback_notify=check_for_stop, timeout_notify=1,
    )
    server = uvicorn.Server(config)
    server.run()
    for request in requests:
        request.unlink(missing_ok=True)


def _stop(host: str, port: int, prefix: str) -> None:
    RUN_DIR.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=RUN_DIR, prefix=prefix, delete=False) as file:
        request = Path(file.name)
    try:
        deadline = time.monotonic() + STOP_TIMEOUT
        while request.exists():
            if time.monotonic() >= deadline:
                raise SystemExit(f"Kein Stopp bestätigt für {host}:{port}. Host und Port prüfen.")
            time.sleep(0.1)
    finally:
        request.unlink(missing_ok=True)
    print(f"Tab-Rezept auf {host}:{port} wurde beendet.")


def main() -> None:
    ap = argparse.ArgumentParser(description="Tab-Rezept Webserver")
    ap.add_argument("command", nargs="?", choices=("start", "stop"), default="start")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    host_key = hashlib.sha256(args.host.encode()).hexdigest()[:16]
    prefix = f"stop-{args.port}-{host_key}-"
    try:
        if args.command == "stop":
            _stop(args.host, args.port, prefix)
        else:
            _start(args.host, args.port, prefix)
    except OSError as exc:
        ap.exit(1, f"Tab-Rezept: {exc}\n")


if __name__ == "__main__":
    main()
