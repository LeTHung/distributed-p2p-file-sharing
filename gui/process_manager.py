"""One OS process per node. Only the tracker gets the temporary DB settings."""
import os
import subprocess
import sys
import threading
from contextlib import nullcontext
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from demo_database import temporary_database

NAMES = ("Tracker", "Seeder A", "Seeder B", "Peer C", "Peer D")
FROZEN = getattr(sys, "frozen", False)
ROOT = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parents[1]


class Manager(QObject):
    line = Signal(int, str)
    ended = Signal(int, int)
    prepared = Signal(object)
    catalog = Signal(object)
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self.jobs = {}
        self.cancelled = set()

    def start(self, index, args, env, temporary=False):
        self.jobs[index] = None
        self.cancelled.discard(index)

        def supervise():
            code = -1
            try:
                with temporary_database() if temporary else nullcontext({}) as db:
                    if index in self.cancelled:
                        code = 0
                        return
                    command = [sys.executable] if FROZEN else [
                        str(Path(sys.executable).with_name("python.exe")), str(ROOT / "studio.py")]
                    with subprocess.Popen(
                        [*command, "--worker", *args], cwd=ROOT, stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf8",
                        errors="replace", creationflags=subprocess.CREATE_NO_WINDOW,
                        env={**os.environ, **env, **db, "PYTHONIOENCODING": "utf8",
                             "PYTHONUNBUFFERED": "1", "P2P_STUDIO": "1"}
                    ) as process:
                        self.jobs[index] = process
                        if index in self.cancelled:
                            process.kill()
                        for line in process.stdout:
                            self.line.emit(index, line.rstrip())
                        code = process.wait()
            except Exception as error:
                self.line.emit(index, f"Lỗi khởi động {type(error).__name__}. Kiểm tra PostgreSQL 18 và cấu hình.")
            finally:
                self.ended.emit(index, code)

        threading.Thread(target=supervise, daemon=True).start()

    def stop(self, index, crash=False):
        self.cancelled.add(index)
        process = self.jobs.get(index)
        if process is None or process.poll() is not None:
            return
        if crash:
            process.kill()
            return
        process.stdin.close()

        def force():
            if process.poll() is None:
                process.kill()
        timer = threading.Timer(4, force)
        timer.daemon = True
        timer.start()

