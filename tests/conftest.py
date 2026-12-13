import os
import sys
import tempfile
from pathlib import Path

import pytest

# Never initialize an installed bot's default runtime in a test process.
ROOT = tempfile.TemporaryDirectory()
os.environ["ASTRBOT_ROOT"] = ROOT.name
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    import socket

    def deny(*args, **kwargs):
        raise AssertionError("Network access in test")

    monkeypatch.setattr(socket, "create_connection", deny)
    monkeypatch.setattr(socket, "getaddrinfo", deny)
