"""所有頁面和選單。每頁提供 draw(畫布)、tap(角落)、long(角落)。

角落是「左上」「右上」「左下」「右下」，判斷不出來時是 None。右上角固定是選單，頁面收不到。
tap() 回傳 True 代表這一頁自己處理了點擊，不要換頁。
long_label 是 None 時長按沒有作用。
"""
import subprocess
import time

from PIL import ImageFont

import monitor
import panel_config as cfg

W, H = 480, 320
BG, CARD, LINE = (12, 16, 24), (24, 32, 46), (52, 66, 88)
TEXT, DIM = (240, 244, 250), (150, 164, 186)
GREEN, AMBER, RED, BLUE = (64, 208, 120), (250, 180, 50), (244, 84, 84), (88, 160, 255)

_fonts = {}


def font(size):
    if size not in _fonts:
        for path, index in cfg.FONTS:
            try:
                _fonts[size] = ImageFont.truetype(path, size, index=index)
                break
            except OSError:
                continue
        else:
            raise SystemExit("找不到中文字型，請先執行：sudo apt install fonts-noto-cjk")
    return _fonts[size]


def text(d, x, y, s, size, color=TEXT, anchor="lm"):
    d.text((x, y), s, font=font(size), fill=color, anchor=anchor)


def fmt(value, spec=".0f", unit=""):
    return "--" if value is None else f"{value:{spec}}{unit}"


def bar(d, x, y, w, h, ratio, color):
    d.rounded_rectangle((x, y, x + w, y + h), h // 2, fill=LINE)
    if ratio:
        fill = max(h, int(w * min(ratio, 1)))
        d.rounded_rectangle((x, y, x + fill, y + h), h // 2, fill=color)


def graph(d, x, y, w, h, values, top, color):
    """折線圖；None 代表沒有資料，線會斷開。"""
    d.line((x, y + h, x + w, y + h), fill=LINE)
    step, last = w / 59, None
    offset = 60 - len(values)
    for i, v in enumerate(values):
        point = None if v is None else (x + (offset + i) * step, y + h - h * min(v / top, 1))
        if point and last:
            d.line((*last, *point), fill=color, width=2)
        last = point


def message(d, title, detail, color):
    text(d, W // 2, 140, title, 40, color, "mm")
    text(d, W // 2, 192, detail, 20, DIM, "mm")


CORNERS = {"左上": (0, 0), "右上": (1, 0), "左下": (0, 1), "右下": (1, 1)}
CELL_W, CELL_H, GAP = 222, 112, 12


def cell(d, corner, label, sub="", color=TEXT, fill=CARD):
    """畫一個占四分之一畫面的大按鈕。"""
    cx, cy = CORNERS[corner]
    x, y = 12 + cx * (CELL_W + GAP), 48 + cy * (CELL_H + GAP)
    d.rounded_rectangle((x, y, x + CELL_W, y + CELL_H), 14, fill=fill)
    mid = y + CELL_H // 2
    text(d, x + CELL_W // 2, mid - (12 if sub else 0), label, 28, color, "mm")
    if sub:
        text(d, x + CELL_W // 2, mid + 24, sub, 17, DIM, "mm")


class Page:
    title = ""
    long_label = None
    tap_label = "點一下換頁"

    def __init__(self, mon):
        self.mon = mon

    def enter(self):
        pass

    def tap(self, corner):
        return False

    def long(self, corner):
        pass


class UsagePage(Page):
    title = "AI 用量"

    def draw(self, d):
        pc = self.mon.pc
        if pc is None:
            return message(d, "桌機離線", "用量由桌機查詢，要先開機", RED)
        if "usage" not in pc:
            return message(d, "桌機程式太舊", "請重新啟動新版的 agent.py", AMBER)
        for i, (key, name) in enumerate((("claude", "Claude"), ("codex", "Codex"))):
            self.card(d, 12 + i * (CELL_W + GAP), name, pc["usage"].get(key) or {})

    @staticmethod
    def card(d, x, name, usage):
        d.rounded_rectangle((x, 48, x + CELL_W, 280), 14, fill=CARD)
        text(d, x + 16, 72, name, 24)
        if usage.get("updated"):
            text(d, x + CELL_W - 16, 73, f"{usage['updated']} 更新", 14, DIM, "rm")
        if usage.get("error"):
            return text(d, x + CELL_W // 2, 168, usage["error"], 19, AMBER, "mm")
        for i, w in enumerate(usage.get("windows", [])[:2]):
            y, used = 112 + i * 88, w["percent"]
            color = GREEN if used < 70 else AMBER if used < 90 else RED
            text(d, x + 16, y, w["label"], 18, DIM)
            text(d, x + CELL_W - 16, y, f"{used:.0f}%", 32, color, "rm")
            bar(d, x + 16, y + 22, CELL_W - 32, 12, used / 100, color)
            if w["reset"]:
                text(d, x + 16, y + 50, f"{w['reset']} 重置", 15, DIM)


class ShortcutPage(Page):
    """右上角保留給選單，所以每個畫面放兩個動作和「更多」；剛好剩三個以內就全部放。"""
    title = "桌機快捷鍵"
    tap_label = "點一下執行"
    SLOTS = ("左上", "左下", "右下")

    def __init__(self, mon):
        super().__init__(mon)
        self.screen = 0

    def enter(self):
        self.screen = 0

    def screens(self):
        actions = (self.mon.pc or {}).get("actions") or []
        if len(actions) <= 3:
            return [actions] if actions else []
        return [actions[i:i + 2] for i in range(0, len(actions), 2)]

    def slots(self):
        """目前畫面的 {角落: 動作}；動作是 None 代表「更多」。"""
        screens = self.screens()
        if not screens:
            return {}
        items = screens[self.screen % len(screens)]
        slots = dict(zip(self.SLOTS, items))
        if len(screens) > 1:
            slots["右下"] = None
        return slots

    @property
    def long_label(self):
        held = [a["name"] for a in self.slots().values() if a and a["hold"]]
        return f"「{held[0]}」要按住" if held else None

    def tap(self, corner):
        slots = self.slots()
        if not slots:
            return False                    # 沒有快捷鍵可用時，照常換頁
        if corner in slots:
            action = slots[corner]
            if action is None:
                self.screen += 1
            elif action["hold"]:
                self.mon.notify(f"「{action['name']}」要按住才會執行", False)
            else:
                self.mon.run_action(action)
        return True

    def long(self, corner):
        action = self.slots().get(corner)
        if action:
            self.mon.run_action(action)

    def draw(self, d):
        if self.mon.pc is None:
            return message(d, "桌機離線", "開機後才能使用快捷鍵", RED)
        slots = self.slots()
        if not slots:
            return message(d, "尚未啟用", "agent.py 要加上 --control", AMBER)
        cell(d, "右上", "選單", color=DIM, fill=BG)
        for corner, action in slots.items():
            if action is None:
                count = len(self.screens())
                cell(d, corner, "更多", f"{self.screen % count + 1} / {count}", BLUE)
            else:
                cell(d, corner, action["name"], "按住執行" if action["hold"] else "")


class PCPage(Page):
    title = "桌機狀態"

    def draw(self, d):
        pc = self.mon.pc
        if not cfg.PC_IP:
            return message(d, "尚未設定", "請在 panel_local.py 填入 PC_IP", AMBER)
        if pc is None:
            if not self.mon.pc_checked:
                return message(d, "連線中…", cfg.PC_IP, DIM)
            return message(d, "桌機離線", "關機、睡眠，或 agent.py 沒有執行", RED)

        gpu, ram = pc.get("gpu") or {}, pc.get("ram") or {}
        temp = gpu.get("temp")
        color = DIM if temp is None else GREEN if temp < 70 else AMBER if temp < 83 else RED

        d.rounded_rectangle((12, 52, 176, 208), 12, fill=CARD)
        text(d, 94, 74, "GPU 溫度", 18, DIM, "mm")
        text(d, 94, 128, fmt(temp, unit="°"), 64, color, "mm")
        text(d, 94, 184, fmt(gpu.get("power"), unit=" W"), 22, TEXT, "mm")

        d.rounded_rectangle((188, 52, 468, 208), 12, fill=CARD)
        usage, used, total = gpu.get("usage"), gpu.get("vram_used"), gpu.get("vram_total")
        text(d, 204, 74, "使用率", 18, DIM)
        text(d, 452, 74, fmt(usage, unit="%"), 24, TEXT, "rm")
        bar(d, 204, 92, 248, 10, (usage or 0) / 100, BLUE)
        text(d, 204, 126, "顯示記憶體", 18, DIM)
        vram = "--" if used is None or not total else f"{used / 1024:.1f} / {total / 1024:.0f} GB"
        text(d, 452, 126, vram, 22, TEXT, "rm")
        ratio = 0 if used is None or not total else used / total
        bar(d, 204, 144, 248, 10, ratio, RED if ratio > 0.92 else GREEN)
        graph(d, 204, 164, 248, 34, list(self.mon.gpu_history), 100, BLUE)

        d.rounded_rectangle((12, 220, 468, 276), 12, fill=CARD)
        text(d, 28, 248, "CPU", 18, DIM)
        text(d, 76, 248, fmt(pc.get("cpu"), unit="%"), 26)
        text(d, 190, 248, "記憶體", 18, DIM)
        text(d, 260, 248, "--" if not ram else f"{ram['used']:.1f} / {ram['total']:.0f} GB", 26)


class WakePage(Page):
    title = "喚醒桌機"
    WAIT = 120

    def __init__(self, mon):
        super().__init__(mon)
        self.sent_at, self.error = None, None

    @property
    def long_label(self):
        return "長按喚醒" if self.mon.mac and self.mon.pc is None else None

    def long(self, corner):
        try:
            monitor.send_wol(self.mon.mac)
            self.sent_at, self.error = time.monotonic(), None
        except OSError as e:
            self.error = e.strerror or str(e)

    def draw(self, d):
        if self.mon.pc is not None:
            self.sent_at = self.error = None
            message(d, "桌機已開機", cfg.PC_IP, GREEN)
        elif self.error:
            message(d, "喚醒失敗", self.error, RED)
        elif self.sent_at is not None:
            waited = int(time.monotonic() - self.sent_at)
            if waited < self.WAIT:
                message(d, "已送出，等待開機", f"{waited} 秒", AMBER)
            else:
                message(d, "桌機沒有回應", "請檢查 BIOS 和網卡的 Wake-on-LAN 設定", RED)
        elif not self.mon.mac:
            message(d, "還不知道 MAC", "桌機開機並執行 agent.py 後會自動記住", AMBER)
        else:
            message(d, "沒偵測到桌機", "按住螢幕送出喚醒訊號", TEXT)
        if self.mon.mac:
            text(d, W // 2, 256, f"MAC {self.mon.mac}", 16, DIM, "mm")


class NetPage(Page):
    title = "網路狀態"

    def draw(self, d):
        n = self.mon.net
        if n is None:
            return message(d, "檢查中…", "", DIM)
        ms = lambda v: "不通" if v is None else f"{v:.0f} ms"
        rows = [
            ("本機 IP", n["ip"] or "沒有連線", n["ip"]),
            ("路由器", f"{n['gateway'] or '--'}   {ms(n['gateway_ms'])}", n["gateway_ms"] is not None),
            ("外網", ms(n["internet_ms"]), n["internet_ms"] is not None),
            ("DNS", "正常" if n["dns"] else "失敗", n["dns"]),
        ]
        for i, (label, value, ok) in enumerate(rows):
            y = 54 + i * 38
            d.rounded_rectangle((12, y, 468, y + 33), 8, fill=CARD)
            d.ellipse((26, y + 11, 38, y + 23), fill=GREEN if ok else RED)
            text(d, 52, y + 16, label, 19, DIM)
            text(d, 454, y + 16, value, 20, TEXT if ok else RED, "rm")
        history = list(self.mon.ping_history)
        top = max([50] + [v for v in history if v is not None])
        text(d, 12, 222, "外網延遲", 15, DIM)
        text(d, 468, 222, f"上限 {top:.0f} ms", 15, DIM, "rm")
        graph(d, 12, 236, 456, 40, history, top, BLUE)


class PowerPage(Page):
    """長按打開選單 → 點一下換選項 → 長按執行。10 秒沒動作就自動取消。"""
    title = "樹莓派電源"
    OPTIONS = [("取消", None), ("重新開機", "reboot"), ("關機", "poweroff")]
    TIMEOUT = 10

    def __init__(self, mon):
        super().__init__(mon)
        self.enter()

    def enter(self):
        self.choice, self.touched, self.status = None, 0, None

    @property
    def long_label(self):
        if self.choice is None:
            return "長按打開選單"
        return f"長按確定「{self.OPTIONS[self.choice][0]}」"

    @property
    def tap_label(self):
        return "點一下換頁" if self.choice is None else "點一下換選項"

    def tap(self, corner):
        if self.choice is None:
            return False
        self.choice = (self.choice + 1) % len(self.OPTIONS)
        self.touched = time.monotonic()
        return True

    def long(self, corner):
        if self.choice is None:
            self.choice, self.touched, self.status = 0, time.monotonic(), None
            return
        label, action = self.OPTIONS[self.choice]
        self.choice = None
        if action:
            self.status = (f"正在{label}…", "") if self.run(action) else \
                (f"無法{label}", "權限不足，請看 README 的說明")

    @staticmethod
    def run(action):
        try:
            return subprocess.run(["sudo", "-n", "systemctl", action], timeout=10).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def draw(self, d):
        if self.choice is not None and time.monotonic() - self.touched > self.TIMEOUT:
            self.choice = None
        if self.choice is None:
            if self.status:
                return message(d, *self.status, AMBER)
            return message(d, "重新開機 / 關機", "按住螢幕打開選單", TEXT)
        for i, (label, action) in enumerate(self.OPTIONS):
            y, on = 60 + i * 72, i == self.choice
            color = (RED if action == "poweroff" else AMBER if action else BLUE) if on else CARD
            d.rounded_rectangle((60, y, 420, y + 60), 12, fill=color)
            text(d, W // 2, y + 29, label, 28, BG if on else DIM, "mm")


PAGES = [PCPage, UsagePage, ShortcutPage, WakePage, NetPage, PowerPage]


class Menu:
    """每個畫面三個頁面，右下角是「更多」或「返回」。"""
    TIMEOUT = 15

    def __init__(self, pages):
        self.pages, self.screen, self.touched = pages, 0, time.monotonic()
        self.count = (len(pages) + 2) // 3

    def expired(self):
        return time.monotonic() - self.touched > self.TIMEOUT

    def tap(self, corner):
        """回傳要前往的頁面編號、"close"，或 None (留在選單)。"""
        self.touched = time.monotonic()
        if corner == "右下":
            if self.screen + 1 >= self.count:
                return "close"
            self.screen += 1
        elif corner:
            index = self.screen * 3 + ("左上", "右上", "左下").index(corner)
            if index < len(self.pages):
                return index
        return None

    def draw(self, d):
        for corner, page in zip(("左上", "右上", "左下"), self.pages[self.screen * 3:][:3]):
            cell(d, corner, page.title)
        last = self.screen + 1 >= self.count
        cell(d, "右下", "返回" if last else "更多", f"{self.screen + 1} / {self.count}", BLUE)
