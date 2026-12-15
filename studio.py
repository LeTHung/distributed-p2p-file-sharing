import sys


def worker():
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
    else:
        from gui.main import run
        run()
