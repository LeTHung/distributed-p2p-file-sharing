import sys


def worker():
    # Frozen Python ignores PYTHONIOENCODING. The supervisor always reads UTF-8.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace", line_buffering=True)
    import _thread
    import threading
    from tracker import server
    from peer import uploader, downloader

    def watch():
        sys.stdin.readline()
        _thread.interrupt_main()

    threading.Thread(target=watch, daemon=True).start()
    sys.argv = sys.argv[2:]
    {"tracker": server.main, "seed": uploader.main, "peer": downloader.main}[sys.argv[0]]()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        worker()
    elif "--demo" in sys.argv:
        from gui.main import run
        run()
    else:
        from gui.workspace import run
        run()
