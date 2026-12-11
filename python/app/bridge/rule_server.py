import atexit
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from app.bridge.cpp_rule_client import CppRuleClient

DEFAULT_URL = "http://127.0.0.1:8080"
BUILD_DIR = Path(__file__).resolve().parents[3] / "cpp" / "build"
LOCAL_HOSTS = {"127.0.0.1", "localhost"}


class RuleServer:
    def __init__(self, url: str = DEFAULT_URL, binary: Optional[Path] = None, wait_seconds: float = 5.0):
        self.url = url.rstrip("/")
        self._binary = binary or self._find_binary()
        self._wait_seconds = wait_seconds
        self._process: Optional[subprocess.Popen] = None

    def is_running(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.url}/health", timeout=1) as response:
                return response.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def ensure_running(self) -> str:
        if self.is_running():
            return "C++-сервер уже працює"
        address = urlparse(self.url)
        if address.hostname not in LOCAL_HOSTS:
            return f"C++-сервер на {self.url} не відповідає"
        if self._binary is None:
            return "C++-сервер не зібраний: виконай cmake --build build у папці cpp"
        port = str(address.port or 8080)
        try:
            self._process = subprocess.Popen(
                [str(self._binary), port],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as error:
            return f"Не вдалося запустити {self._binary.name}: {error.strerror}. Перезбери C++-сервер"
        atexit.register(self.stop)
        if threading.current_thread() is threading.main_thread() and signal.getsignal(signal.SIGTERM) is signal.SIG_DFL:
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        deadline = time.monotonic() + self._wait_seconds
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                return f"C++-сервер не запустився: можливо, порт {port} зайнятий"
            if self.is_running():
                return f"C++-сервер запущено автоматично на порту {port}"
            time.sleep(0.1)
        return "C++-сервер запущено, але він не відповідає"

    def stop(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
            try:
                self._process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None

    @staticmethod
    def _find_binary() -> Optional[Path]:
        for name in ("rule_server", "rule_server.exe", "Release/rule_server.exe", "Debug/rule_server.exe"):
            candidate = BUILD_DIR / name
            if candidate.is_file():
                return candidate
        return None


def connect() -> CppRuleClient:
    server = RuleServer(os.getenv("CPP_URL", DEFAULT_URL))
    print(server.ensure_running())
    return CppRuleClient(server.url)
