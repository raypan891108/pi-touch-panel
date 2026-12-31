"""8 位元並列 (8080 介面) TFT 驅動，只寫不讀。"""
import time

import config
from gpio import GPIO, GPCLR0, GPSET0, PULL_NONE

BLACK, WHITE = (0, 0, 0), (255, 255, 255)
RED, GREEN, BLUE = (255, 0, 0), (0, 255, 0), (0, 0, 255)
YELLOW, CYAN, GRAY = (255, 255, 0), (0, 255, 255), (128, 128, 128)

# 各晶片在 Sleep Out 之後要送的 (指令, 參數)
INIT = {
    "GENERIC": [],
    "ILI9486": [
        (0xC2, [0x44]),                          # Power Control 3
        (0xC5, [0x00, 0x00, 0x00, 0x00]),        # VCOM
        (0xE0, [0x0F, 0x1F, 0x1C, 0x0C, 0x0F, 0x08, 0x48, 0x98,   # 正 Gamma
                0x37, 0x0A, 0x13, 0x04, 0x11, 0x0D, 0x00]),
        (0xE1, [0x0F, 0x32, 0x2E, 0x0B, 0x0D, 0x05, 0x47, 0x75,   # 負 Gamma
                0x37, 0x06, 0x10, 0x03, 0x24, 0x20, 0x00]),
    ],
    "ST7796": [
        (0xF0, [0xC3]), (0xF0, [0x96]),          # 解鎖延伸指令
        (0xB4, [0x01]),                          # Inversion Control
        (0xB6, [0x80, 0x02, 0x3B]),              # Display Function
        (0xE8, [0x40, 0x8A, 0x00, 0x00, 0x29, 0x19, 0xA5, 0x33]),
        (0xC1, [0x06]), (0xC2, [0xA7]),          # Power Control
        (0xC5, [0x18]),                          # VCOM
        (0xE0, [0xF0, 0x09, 0x0B, 0x06, 0x04, 0x15, 0x2F,          # 正 Gamma
                0x54, 0x42, 0x3C, 0x17, 0x14, 0x18, 0x1B]),
        (0xE1, [0xE0, 0x09, 0x0B, 0x06, 0x04, 0x03, 0x2B,          # 負 Gamma
                0x43, 0x42, 0x3B, 0x16, 0x14, 0x17, 0x1B]),
        (0xF0, [0x3C]), (0xF0, [0x69]),          # 重新上鎖
    ],
    "ILI9481": [
        (0xD0, [0x07, 0x42, 0x18]),              # Power Setting
        (0xD1, [0x00, 0x07, 0x10]),              # VCOM
        (0xD2, [0x01, 0x02]),                    # Power, Normal Mode
        (0xC0, [0x10, 0x3B, 0x00, 0x02, 0x11]),  # Panel Driving
        (0xC5, [0x03]),                          # Frame Rate
    ],
}

MADCTL = {0: 0x40, 90: 0x20, 180: 0x80, 270: 0xE0}


def rgb565(color):
    r, g, b = color
    return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)


class LCD:
    def __init__(self, gpio=None):
        self.gpio = gpio or GPIO()
        self.pins = config.PINS
        if len(set(self.pins.values())) != len(self.pins):
            raise ValueError("config.PINS 裡有兩個訊號用了同一支 GPIO")
        self._wr = 1 << self.pins["WR"]

        # 預先算好每個 byte 對應的腳位，刷畫面時只查表
        data = [1 << self.pins[f"D{i}"] for i in range(8)]
        self._set = [sum(m for i, m in enumerate(data) if b >> i & 1) for b in range(256)]
        self._clr = [(sum(data) - s) | self._wr for s in self._set]   # 同時把 WR 拉低

        landscape = config.ROTATION in (90, 270)
        self.width, self.height = (480, 320) if landscape else (320, 480)
        self.claim_bus()
        self.init_panel()

    # ---- 匯流排 ----
    def claim_bus(self):
        """把共用腳位全部收回來給 LCD 用 (讀完觸控後也會呼叫)。CS 一定最先拉高。"""
        for name in ["CS", "WR", "RS", "RST"] + [f"D{i}" for i in range(8)]:
            self.gpio.output(self.pins[name], 1)
            self.gpio.pull(self.pins[name], PULL_NONE)

    def _write(self, data):
        """WR 由低變高的瞬間，螢幕會讀走 D0-D7。"""
        reg, s, c, wr = self.gpio.reg, self._set, self._clr, self._wr
        if config.BUS_DELAY:              # 重複寫同樣的值來拉長每個階段
            repeat = range(config.BUS_DELAY)
            for b in data:
                for _ in repeat:
                    reg[GPCLR0] = c[b]
                    reg[GPSET0] = s[b]
                for _ in repeat:
                    reg[GPSET0] = wr
            return
        for b in data:
            reg[GPCLR0] = c[b]
            reg[GPSET0] = s[b]
            reg[GPSET0] = wr

    def command(self, cmd, params=()):
        g, p = self.gpio, self.pins
        g.write(p["CS"], 0)
        g.write(p["RS"], 0)
        self._write([cmd])
        g.write(p["RS"], 1)
        self._write(params)
        g.write(p["CS"], 1)

    # ---- 初始化 ----
    def init_panel(self):
        g, rst = self.gpio, self.pins["RST"]
        g.write(rst, 1); time.sleep(0.01)
        g.write(rst, 0); time.sleep(0.02)
        g.write(rst, 1); time.sleep(0.15)

        self.command(0x01); time.sleep(0.15)      # Software Reset
        self.command(0x11); time.sleep(0.15)      # Sleep Out
        for cmd, params in INIT[config.CONTROLLER]:
            self.command(cmd, params)
        self.command(0x3A, [0x55])                # 每像素 16 bits (RGB565)
        self.command(0x36, [MADCTL[config.ROTATION] | (0x08 if config.BGR else 0)])
        self.command(0x21 if config.INVERT else 0x20)
        self.command(0x29); time.sleep(0.05)      # Display On

    # ---- 繪圖 ----
    def _window(self, x, y, w, h):
        x2, y2 = x + w - 1, y + h - 1
        self.command(0x2A, [x >> 8, x & 255, x2 >> 8, x2 & 255])
        self.command(0x2B, [y >> 8, y & 255, y2 >> 8, y2 & 255])

    def _pixels(self, data):
        g, p = self.gpio, self.pins
        g.write(p["CS"], 0)
        g.write(p["RS"], 0)
        self._write([0x2C])
        g.write(p["RS"], 1)
        self._write(data)
        g.write(p["CS"], 1)
        self.command(0x00)      # NOP：結束寫入模式，之後讀觸控的雜訊不會被當成像素

    def rect(self, x, y, w, h, color):
        """填滿矩形，超出螢幕的部分會自動裁掉。"""
        x2, y2 = min(x + w, self.width), min(y + h, self.height)
        x, y = max(x, 0), max(y, 0)
        if x >= x2 or y >= y2:
            return
        self._window(x, y, x2 - x, y2 - y)
        self._pixels(rgb565(color).to_bytes(2, "big") * ((x2 - x) * (y2 - y)))

    def fill(self, color):
        self.rect(0, 0, self.width, self.height, color)

    def image(self, img, x=0, y=0):
        """顯示 Pillow 圖片，必須整張都在螢幕範圍內。"""
        w, h = img.size
        if x < 0 or y < 0 or x + w > self.width or y + h > self.height:
            raise ValueError("圖片超出螢幕範圍")
        raw = img.convert("RGB").tobytes()
        out = bytearray(w * h * 2)
        out[0::2] = bytes((r & 0xF8) | (g >> 5) for r, g in zip(raw[0::3], raw[1::3]))
        out[1::2] = bytes(((g & 0x1C) << 3) | (b >> 3) for g, b in zip(raw[1::3], raw[2::3]))
        self._window(x, y, w, h)
        self._pixels(out)

    def text(self, x, y, message, color=WHITE, bg=BLACK, size=20):
        """英數字用內建字型；中文請改用自己的 TTF 字型檔。"""
        from PIL import Image, ImageDraw, ImageFont
        try:
            font = ImageFont.load_default(size)
        except TypeError:                         # 舊版 Pillow 不能指定大小
            font = ImageFont.load_default()
        box = font.getbbox(message)
        img = Image.new("RGB", (int(box[2]) + 2, int(box[3]) + 2), bg)
        ImageDraw.Draw(img).text((0, 0), message, font=font, fill=color)
        self.image(img, x, y)

    def close(self):
        self.gpio.close()
