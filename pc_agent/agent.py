"""在 Windows 桌機上執行，把電腦狀態和 AI 用量提供給樹莓派面板。

只用 Python 內建功能，不用安裝套件：
    python agent.py --allow 樹莓派的IP
    python agent.py --allow 樹莓派的IP --control      另外啟用桌機快捷鍵

只回應 --allow 列出的 IP 和本機，其他裝置會被拒絕。
沒有加 --control 時只能讀狀態，不能控制電腦。
"""
import argparse
import csv
import ctypes
import json
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import actions
from usage import UsagePoller

GPU_FIELDS = "name,temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw,power.limit"


def number(text):
    try:
        return float(text)
    except ValueError:              # nvidia-smi 對不支援的欄位會回 [N/A]
        return None


def read_gpu():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, f"--query-gpu={GPU_FIELDS}", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        name, *values = [v.strip() for v in next(csv.reader(out.splitlines()))]
        keys = ("temp", "usage", "vram_used", "vram_total", "power", "power_limit")
        return {"name": name, **dict(zip(keys, map(number, values)))}
    except (subprocess.SubprocessError, OSError, StopIteration, ValueError):
        return None


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
        (n, ctypes.c_ulonglong) for n in ("total", "avail", "total_page", "avail_page",
                                          "total_virtual", "avail_virtual", "avail_ext")]


def read_ram():
    m = MemoryStatus()
    m.length = ctypes.sizeof(m)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        return None
    return {"used": (m.total - m.avail) / 2**30, "total": m.total / 2**30}


class Stats:
    """快取 1 秒，避免太常呼叫 nvidia-smi。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.cached, self.cached_at = None, 0
        self.cpu_last = self.cpu_times()

    @staticmethod
    def cpu_times():
        t = [ctypes.c_ulonglong() for _ in range(3)]
        ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, t))
        idle, kernel, user = (v.value for v in t)
        return idle, kernel + user          # kernel 時間已包含 idle

    def read_cpu(self):
        idle0, total0 = self.cpu_last
        self.cpu_last = idle, total = self.cpu_times()
        return 100 * (1 - (idle - idle0) / (total - total0)) if total > total0 else None

    def get(self):
        with self.lock:
            if self.cached is None or time.monotonic() - self.cached_at > 1:
                self.cached = {"ok": True, "gpu": read_gpu(), "cpu": self.read_cpu(),
                               "ram": read_ram()}
                self.cached_at = time.monotonic()
            return self.cached


def make_handler(stats, usage, control, allowed):
    class Handler(BaseHTTPRequestHandler):
        timeout = 10

        def reply(self, status, data):
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def permitted(self):
            if self.client_address[0] in allowed:
                return True
            print(f"已拒絕 {self.client_address[0]}（不在 --allow 清單）")
            self.reply(403, {"error": "not_allowed"})
            return False

        def do_GET(self):
            if not self.permitted():
                return
            if self.path != "/stats":
                return self.reply(404, {"error": "not_found"})
            self.reply(200, {**stats.get(), "usage": usage.get(),
                             "actions": control.listing() if control else []})

        def do_POST(self):
            if not self.permitted():
                return
            length = self.headers.get("Content-Length", "")
            if self.path != "/action" or not control:
                return self.reply(404, {"error": "not_found"})
            if not length.isdigit() or int(length) > 1024:
                return self.reply(400, {"error": "bad_request"})
            status, error = control.handle(self.rfile.read(int(length)))
            if error:
                print(f"已拒絕快捷鍵：{error}")
            self.reply(status, {"error": error} if error else {"ok": True})

        def log_message(self, *args):
            pass

    return Handler


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow", nargs="+", default=[], metavar="IP", help="允許讀取的樹莓派 IP")
    ap.add_argument("--control", action="store_true", help="允許面板使用桌機快捷鍵")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    host = "0.0.0.0" if args.allow else "127.0.0.1"
    control = None
    if args.control:
        control = actions.Controller(actions.load_key(), actions.load_actions())
    server = ThreadingHTTPServer((host, args.port), make_handler(
        Stats(), UsagePoller(), control, {"127.0.0.1", *args.allow}))
    print(f"執行中，連接埠 {args.port}，允許：{', '.join(args.allow) or '只有本機'}，"
          f"快捷鍵：{'啟用' if control else '關閉'}。按 Ctrl+C 結束")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
