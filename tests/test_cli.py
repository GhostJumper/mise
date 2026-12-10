import os
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

import pytest

from tab_recipe import __main__ as cli


def test_stop_shuts_down_only_the_requested_server(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "RUN_DIR", tmp_path)
    with socket.socket() as unrelated, socket.socket() as available:
        unrelated.bind(("127.0.0.1", 0))
        unrelated.listen()
        available.bind(("127.0.0.1", 0))
        port = available.getsockname()[1]
        other_port = unrelated.getsockname()[1]
        available.close()

        start = (
            "from pathlib import Path; from tab_recipe import __main__ as cli; "
            "cli.RUN_DIR = Path.cwd(); cli.main()"
        )
        with subprocess.Popen(
            [sys.executable, "-c", start, "--port", str(port)],
            cwd=tmp_path,
            env={**os.environ, "TAB_RECIPE_DB": ":memory:"},
        ) as server:
            try:
                deadline = time.monotonic() + 10
                while True:
                    try:
                        with urlopen(f"http://127.0.0.1:{port}/api/themes", timeout=1) as response:
                            assert response.status == 200
                        break
                    except URLError:
                        if server.poll() is not None or time.monotonic() >= deadline:
                            raise
                        time.sleep(0.1)

                with monkeypatch.context() as stop:
                    stop.setattr(cli, "STOP_TIMEOUT", 0.1)
                    stop.setattr(sys, "argv", ["tab-recipe", "stop", "--port", str(other_port)])
                    with pytest.raises(SystemExit, match="Kein Stopp bestätigt"):
                        cli.main()
                assert server.poll() is None
                with socket.create_connection(("127.0.0.1", other_port), timeout=1):
                    pass

                monkeypatch.setattr(sys, "argv", ["tab-recipe", "stop", "--port", str(port)])
                cli.main()
                assert server.wait(timeout=5) == 0
                assert not list(tmp_path.glob("stop-*"))
            finally:
                if server.poll() is None:
                    server.terminate()
