"""Desktop console for the local Tracker and peer processes."""
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

from common.metadata import build_metadata, torrent_bytes

ROOT = Path(__file__).resolve().parent
INK, BLUE, GREEN, BG = "#142742", "#2359cb", "#087d68", "#eef3f9"
NODES = ("Tracker", "Seeder A", "Seeder B", "Peer C", "Peer D")
# A closed control pipe also stops children if the dashboard exits unexpectedly.
RUNNER = """
import runpy, sys, threading, _thread
def watch():
    sys.stdin.readline()
    _thread.interrupt_main()
threading.Thread(target=watch, daemon=True).start()
sys.argv = sys.argv[1:]
runpy.run_module(sys.argv[0], run_name='__main__')
"""


class Dashboard:
    def __init__(self, root):
        self.root = root
        root.title("P2P Studio   /   Nhóm 6")
        root.geometry("1060x745")
        root.minsize(920, 680)
        root.configure(bg=BG)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.events = queue.Queue()
        self.jobs = {}
        self.database_env = {}
        self.source = self.meta = None
        self.parts = {}
        self.folder = ROOT / "downloads" / uuid4().hex[:10]
        self.status, self.actions = {}, {}
        bar = tk.Frame(root, bg=INK, padx=22, pady=14)
        bar.pack(fill="x")
        self.label(bar, "P2P Studio", 17, "white").pack(side="left")
        self.label(bar, "NHÓM 6    /    BITTORRENT LITE", 10, "#9ec5ff").pack(side="right")
        body = tk.Frame(root, bg=BG, padx=20, pady=14)
        body.pack(fill="both", expand=True)
        tools = tk.Frame(body, bg=BG)
        tools.pack(fill="x")
        self.button(tools, "Chọn tệp", self.choose).pack(side="left")
        self.button(tools, "Tạo mẫu 8 MiB", self.sample, GREEN).pack(side="left", padx=6)
        self.button(tools, "Xuất .torrent", self.export).pack(side="left")
        self.button(tools, "Mở kết quả", self.open_folder, INK).pack(side="right")
        self.name = self.label(body, "Chọn tệp hoặc tạo mẫu để bắt đầu", 11)
        self.name.pack(anchor="w", pady=8)
        cards = tk.Frame(body, bg=BG)
        cards.pack(fill="x")
        for i, node in enumerate(NODES):
            cards.columnconfigure(i, weight=1, uniform="node")
            box = tk.Frame(cards, bg="white", padx=10, pady=10)
            box.grid(row=0, column=i, sticky="ew", padx=3)
            self.label(box, node, 12).pack()
            self.status[node] = self.label(box, "Chưa chạy", 10, "#64748b")
            self.status[node].pack(pady=5)
            self.actions[node] = self.button(box, "Bật" if i < 3 else "Tải và chia sẻ",
                                             lambda n=node: self.toggle(n))
            self.actions[node].pack(fill="x")
        strip = tk.Frame(body, bg=BG)
        strip.pack(fill="x", pady=10)
        self.label(strip, "Giới hạn mỗi nguồn (KiB/s)", 10).pack(side="left")
        self.rate = ttk.Combobox(strip, values=(256, 512, 1024, 2048), width=7, state="readonly")
        self.rate.set(512)
        self.rate.pack(side="left", padx=8)
        self.button(strip, "Ngắt đột ngột Seeder A", self.crash, "#ac3d36").pack(side="right")
        self.label(body, "Chunk đã xác minh     •     Xanh dương  Seeder A     •     Xanh lá  Seeder B     •     Tím  Peer", 10).pack(anchor="w")
        self.maps = {}
        for node in NODES[3:]:
            row = tk.Frame(body, bg=BG)
            row.pack(fill="x", pady=4)
            counter = self.label(row, node, 10)
            counter.config(width=19, anchor="w")
            counter.pack(side="left")
            canvas = tk.Canvas(row, height=28, bg="white", highlightthickness=0)
            canvas.pack(fill="x", expand=True)
            self.maps[node] = counter, canvas
            canvas.bind("<Configure>", lambda e, n=node: self.draw(n))
        self.flow = self.label(body, "Bật Tracker → Bật hai Seeder → Tải bằng Peer C hoặc D", 11, BLUE)
        self.flow.pack(anchor="w", pady=7)
        self.log = tk.Text(body, height=9, bg=INK, fg="#e6efff", font=("Consolas", 10),
                           wrap="word", relief="flat", padx=12, pady=10, state="disabled")
        self.log.pack(fill="both", expand=True)
        self.root.after(80, self.poll)

    def label(self, parent, text, size, color=INK):
        return tk.Label(parent, text=text, font=("Segoe UI", size, "bold"),
                        bg=parent["bg"], fg=color)

    def button(self, parent, text, action, color=BLUE):
        return tk.Button(parent, text=text, command=action, bg=color, fg="white", relief="flat",
                         padx=10, pady=6, cursor="hand2", font=("Segoe UI", 10, "bold"))

    def choose(self):
        path = filedialog.askopenfilename()
        if path:
            self.load(Path(path))

    def sample(self):
        path = ROOT / "data" / ("demo-" + uuid4().hex[:8] + ".bin")
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(os.urandom(8 * 1024 * 1024))
        self.load(path)

    def load(self, path):
        if any(n != "Tracker" for n in self.jobs):
            return messagebox.showinfo("Đổi tệp", "Dừng các peer trước khi đổi tệp.")
        try:
            meta = build_metadata(path, 131072)
            if not meta["total_chunks"]:
                raise ValueError("Hãy chọn tệp có dữ liệu.")
        except (ValueError, OSError) as error:
            return messagebox.showerror("Tệp", str(error))
        self.source, self.meta = path, meta
        self.folder = ROOT / "downloads" / uuid4().hex[:10]
        self.parts.clear()
        self.name.config(text=f"{path.name[:45]}   •   {meta['total_chunks']} chunk × 128 KiB   •   SHA-256  {meta['file_id'][:16]}…")
        for node in self.maps:
            self.draw(node)

    def export(self):
        if not self.source:
            return messagebox.showinfo("Metadata", "Chọn tệp trước.")
        path = filedialog.asksaveasfilename(initialfile=self.source.name + ".torrent", defaultextension=".torrent")
        if path:
            try:
                payload = torrent_bytes(self.source, 131072)
                with open(path, "xb") as target:
                    target.write(payload)
                self.flow.config(text="Đã xuất " + Path(path).name)
            except (OSError, ValueError) as error:
                messagebox.showerror("Xuất tệp", str(error))

    def open_folder(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        os.startfile(self.folder)

    def draw(self, node):
        if not self.meta:
            return
        counter, canvas = self.maps[node]
        total = self.meta["total_chunks"]
        parts = self.parts.get(node, {})
        counter.config(text=f"{node}    {len(parts)}/{total}")
        canvas.delete("all")
        width = canvas.winfo_width()
        for i, color in parts.items():
            canvas.create_rectangle(i*width/total, 2, (i+1)*width/total, 26, fill=color, outline="")

    def toggle(self, node):
        if node in self.jobs:
            return self.stop(node)
        i = NODES.index(node)
        if i and not self.meta:
            return messagebox.showinfo("Chọn tệp", "Chọn tệp trước khi bật peer.")
        if i and "Tracker" not in self.jobs:
            return messagebox.showinfo("Tracker", "Bật Tracker trước.")
        args = ["tracker.server"]
        if i:
            identity = ["--peer-id", node.replace(" ", "-"), "--upload-rate", str(int(self.rate.get())*1024)]
            if i <= 2:
                args = ["peer.uploader", str(self.source), "--port", str(7000+i), "--chunk-size", "131072", *identity]
            else:
                args = ["peer.downloader", self.meta["file_id"], "--output-dir", str(self.folder / node),
                        "--serve-port", str(7000+i), "--workers", "2", *identity]
                self.parts[node] = {}
                self.draw(node)
        exe = Path(sys.executable).with_name("python.exe")
        proc = subprocess.Popen([exe, "-u", "-c", RUNNER, *args], cwd=ROOT,
                                creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf8",
                                errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf8", **(self.database_env if not i else {})})
        self.jobs[node] = proc
        self.actions[node].config(text="Dừng", bg=INK)
        self.status[node].config(text="Đang khởi động", fg=BLUE)

        def read():
            for line in proc.stdout:
                self.events.put((node, line.strip()))
            self.events.put((node, proc.wait()))
        threading.Thread(target=read, daemon=True).start()

    def stop(self, node):
        proc = self.jobs[node]
        proc.stdin.close()
        self.root.after(3500, lambda: proc.kill() if proc.poll() is None else None)

    def crash(self):
        if "Seeder A" in self.jobs:
            self.jobs["Seeder A"].kill()

    def poll(self):
        for _ in range(150):
            try:
                node, line = self.events.get_nowait()
            except queue.Empty:
                break
            if isinstance(line, int):
                self.jobs.pop(node)
                self.actions[node].config(text="Tải và chia sẻ" if node in self.maps else "Bật", bg=BLUE)
                self.status[node].config(text="Đã dừng" if not line else "Đã ngắt", fg="#9d403a")
                line = f"Đã thoát ({line})"
            if "listening" in line or "Sharing verified" in line:
                self.status[node].config(text="Đang phục vụ", fg=GREEN)
            match = re.search(r"Chunk (\d+) OK ← Seeder (\S+)", line)
            if node in self.maps and match:
                idx, source = match.groups()
                self.parts[node][int(idx)] = {"Seeder-A": BLUE, "Seeder-B": GREEN}.get(source, "#8655cf")
                self.flow.config(text=f"{source}   →   {node}     •     Chunk {idx} đúng SHA-256")
                self.draw(node)
            if "Downloaded and sharing" in line:
                self.status[node].config(text="Đã ghép • Seed", fg=GREEN)
                self.parts[node].update({i: self.parts[node].get(i, "#8655cf") for i in range(self.meta["total_chunks"])})
                self.draw(node)
            if "[FAILOVER]" in line or "TFT grant" in line or "Tracker startup failed" in line:
                self.flow.config(text=line[-105:])
            self.log.config(state="normal")
            self.log.insert("end", f"{node:10}  {line}\n")
            self.log.delete("1.0", "end-600lines")
            self.log.see("end")
            self.log.config(state="disabled")
        self.root.after(80, self.poll)

    def close(self):
        for node in list(self.jobs):
            self.stop(node)
        self.root.withdraw()
        self.root.after(3700, self.root.destroy)


if __name__ == "__main__":
    window = tk.Tk()
    app = Dashboard(window)
    from common.config import load_settings
    from demo_database import temporary_database
    import socket
    from contextlib import nullcontext

    try:
        settings = load_settings()
        database = nullcontext({})
        try:
            with socket.create_connection((settings.postgres_host, settings.postgres_port), timeout=1):
                pass
        except OSError:
            if messagebox.askyesno("PostgreSQL", "Không kết nối được PostgreSQL. Dùng cơ sở dữ liệu tạm cho phiên demo?"):
                database = temporary_database()
                app.flow.config(text="Đang chuẩn bị PostgreSQL tạm…")
                window.update_idletasks()
        with database as app.database_env:
            app.flow.config(text="Bật Tracker → Bật hai Seeder → Tải bằng Peer C hoặc D")
            window.mainloop()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        messagebox.showerror("Khởi động", str(error))
