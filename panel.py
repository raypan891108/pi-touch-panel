"""樹莓派面板主程式：python3 panel.py

右上角是選單，點其他地方換頁，長按執行該頁的動作。按 Ctrl+C 結束。
"""
import json
import pathlib
import signal
import time
from collections import Counter

from PIL import Image, ImageChops, ImageDraw

import config
import panel_config as cfg

config.ROTATION = cfg.ROTATION          # 必須在建立 LCD 之前設定
config.BUS_DELAY = cfg.BUS_DELAY

import lcd as L
import pages as P
from monitor import Monitor
from touch import Touch

ZONE_FILE = pathlib.Path(__file__).with_name("touch_zone.json")
BAND = 16               # 每次最多重畫幾列，畫的空檔會檢查觸控
HOLD_Y, HOLD_H = 314, 6 # 最底下保留給長按進度條，頁面不會畫到這裡


class Gesture:
    """把觸控變成 (動作, 角落) 事件，動作是 "tap" 或 "long"。

    連續兩次讀到按下才算按下；要持續放開 RELEASE 秒才算放開，手指輕微抖動不會中斷長按。
    按住期間一直判斷角落，取最常出現的那個。
    """
    RELEASE = 0.08

    def __init__(self, touch, corners):
        self.touch = touch
        self.corners = {tuple(zone): corner for corner, zone in corners.items()}
        self.down_at, self.seen_at, self.last_raw, self.fired = None, 0, False, False
        self.votes, self.events = Counter(), []

    def _emit(self, kind):
        best = self.votes.most_common(1)
        self.events.append((kind, best[0][0] if best else None))

    def _vote(self):
        zone = self.touch.zone()
        if zone in self.corners:
            self.votes[self.corners[zone]] += 1
        return zone is not None

    def poll(self):
        raw = self.touch.pressed() if self.down_at is None else self._vote()
        now = time.monotonic()
        confirmed, self.last_raw = raw and self.last_raw, raw
        if raw:
            self.seen_at = now
        if self.down_at is None:
            if confirmed:
                self.down_at, self.fired = now, False
                self.votes.clear()
                self._vote()
        elif raw:
            if not self.fired and now - self.down_at >= cfg.LONG_PRESS:
                self.fired = True
                self._emit("long")
        elif now - self.seen_at >= self.RELEASE:
            if not self.fired:
                self._emit("tap")
            self.down_at = None

    def progress(self):
        """長按進度 0 到 1；剛碰到的前 0.25 秒不顯示，點一下才不會閃。"""
        if self.down_at is None or self.fired:
            return 0
        held = time.monotonic() - self.down_at
        return 0 if held < 0.25 else min(held / cfg.LONG_PRESS, 1)


class Screen:
    """只重畫有變化的部分，全螢幕重畫對 Python 來說太慢。"""

    def __init__(self, lcd):
        self.lcd = lcd
        self.shown = Image.new("RGB", (lcd.width, lcd.height), P.BG)
        lcd.fill(P.BG)
        self.hold_w = 0
        self.refresh_y = 0

    def refresh(self):
        """每次重送一小條，就算有雜點，約 20 秒內也會自動修好。"""
        y = self.refresh_y
        box = (0, y, self.shown.width, min(y + BAND, HOLD_Y))
        self.lcd.image(self.shown.crop(box), 0, y)
        self.refresh_y = y + BAND if y + BAND < HOLD_Y else 0

    def show(self, img, gesture):
        """有新的觸控事件就提早結束，剩下的部分下次再畫。"""
        diff = ImageChops.difference(img, self.shown)
        for y in range(0, img.height, BAND):
            box = diff.crop((0, y, img.width, min(y + BAND, img.height))).getbbox()
            if not box:
                continue
            x0, y0, x1, y1 = box[0], y + box[1], box[2], y + box[3]
            part = img.crop((x0, y0, x1, y1))
            self.lcd.image(part, x0, y0)
            self.shown.paste(part, (x0, y0))
            gesture.poll()
            if gesture.events:
                return

    def hold(self, ratio):
        w = int(self.lcd.width * ratio)
        if w > self.hold_w:
            self.lcd.rect(self.hold_w, HOLD_Y, w - self.hold_w, HOLD_H, P.AMBER)
        elif w < self.hold_w:
            self.lcd.rect(w, HOLD_Y, self.hold_w - w, HOLD_H, P.BG)
        self.hold_w = w


class App:
    NOTICE = 4              # 快捷鍵結果顯示幾秒

    def __init__(self, mon):
        self.mon = mon
        self.pages = [page(mon) for page in P.PAGES]
        self.index, self.menu = 0, None

    @property
    def page(self):
        return self.pages[self.index]

    @property
    def can_hold(self):
        return self.menu is None and self.page.long_label is not None

    def go(self, index):
        self.index, self.menu = index % len(self.pages), None
        self.page.enter()

    def handle(self, event):
        kind, corner = event
        if self.menu:
            target = self.menu.tap(corner)
            if target == "close":
                self.menu = None
            elif target is not None:
                self.go(target)
        elif kind == "long" and self.can_hold:
            self.page.long(corner)
        elif corner == "右上":
            self.menu = P.Menu(self.pages)
        elif kind == "tap" and not self.page.tap(corner):
            self.go(self.index + 1)

    def render(self):
        if self.menu and self.menu.expired():
            self.menu = None
        img = Image.new("RGB", (P.W, P.H), P.BG)
        d = ImageDraw.Draw(img)
        if self.menu:
            P.text(d, 14, 24, "選單", 24)
            self.menu.draw(d)
            P.text(d, P.W // 2, 300, "點一下選擇", 16, P.DIM, "mm")
            return img

        P.text(d, 14, 24, self.page.title, 24)
        for i in range(len(self.pages)):
            x = 206 + i * 16
            r = 4 if i == self.index else 2
            d.ellipse((x - r, 24 - r, x + r, 24 + r), fill=P.TEXT if i == self.index else P.LINE)
        d.rounded_rectangle((378, 8, 468, 40), 10, fill=P.CARD)
        for y in (18, 24, 30):
            d.line((390, y, 408, y), fill=P.TEXT, width=2)
        P.text(d, 418, 24, "選單", 18)
        self.page.draw(d)

        hint, color = self.page.tap_label, P.DIM
        if self.page.long_label:
            hint += "　" + self.page.long_label
        if self.mon.notice and time.monotonic() - self.mon.notice[2] < self.NOTICE:
            hint, color = self.mon.notice[0], P.GREEN if self.mon.notice[1] else P.AMBER
        P.text(d, P.W // 2, 300, hint, 16, color, "mm")
        return img


def loop(app, screen, gesture, running=lambda: True):
    next_draw = 0
    while running():
        gesture.poll()
        if gesture.events:
            for event in gesture.events:
                app.handle(event)
            gesture.events.clear()
            next_draw = 0
        screen.hold(gesture.progress() if app.can_hold else 0)
        # 按住時不重畫，讓長按計時和進度條保持順暢
        if time.monotonic() >= next_draw and gesture.down_at is None or next_draw == 0:
            next_draw = time.monotonic() + 1
            screen.show(app.render(), gesture)
            if not gesture.events and gesture.down_at is None:
                screen.refresh()
        time.sleep(0.02)


def load_corners():
    try:
        saved = json.loads(ZONE_FILE.read_text())
    except OSError:
        saved = {}
    if saved.get("rotation") != cfg.ROTATION:
        raise SystemExit("還沒學習四個角落，或改過螢幕方向，請先執行：python3 test_corners.py")
    return saved["corners"]


def main():
    corners = load_corners()
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    lcd = L.LCD()
    try:
        touch = Touch(lcd, use_adc=False)
        mon = Monitor()
        mon.start()
        loop(App(mon), Screen(lcd), Gesture(touch, corners))
    except KeyboardInterrupt:
        print("\n結束")
    finally:
        lcd.claim_bus()
        lcd.fill(L.BLACK)
        lcd.close()


if __name__ == "__main__":
    main()
