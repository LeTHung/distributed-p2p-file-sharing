"""Optional, disposable PostgreSQL cluster for the Windows demo."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile


@contextmanager
def temporary_database():
    binary = Path(os.environ["ProgramFiles"]) / "PostgreSQL" / "18" / "bin"
    with tempfile.TemporaryDirectory(prefix="p2p-demo-") as directory:
        folder = Path(directory)
        cluster = folder / "cluster"
        password = secrets.token_urlsafe(24)
        secret = folder / "password"
        secret.write_text(password)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]

        def run(args):
            subprocess.run(args, check=True, creationflags=subprocess.CREATE_NO_WINDOW,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        run([binary / "initdb.exe", "-D", cluster, "-U", "studio", "--pwfile", secret,
             "--auth=scram-sha-256", "--locale=C", "--encoding=UTF8"])
        secret.unlink()
        ctl = [binary / "pg_ctl.exe", "-D", cluster, "-w"]
        run([*ctl, "-l", folder / "postgres.log", "-o", f"-h 127.0.0.1 -p {port}", "start"])
        try:
            yield dict(POSTGRES_HOST="127.0.0.1", POSTGRES_PORT=str(port), POSTGRES_DB="postgres",
                       POSTGRES_USER="studio", POSTGRES_PASSWORD=password)
        finally:
            run([*ctl, "-m", "fast", "stop"])
