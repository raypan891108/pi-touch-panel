"""四線電阻觸控，腳位和 LCD 共用。

pressed()   只需要 GPIO，不用 ADC 就能知道有沒有按
position()  需要 MCP3008 讀類比電壓，才知道按在哪裡
"""
import json
import pathlib
import time

import config
from gpio import PULL_NONE, PULL_UP

CAL_FILE = pathlib.Path(__file__).with_name("touch_cal.json")


DEFAULT_MODE = ("pull2", False, 0)      # (方法, 是否交換兩片膜, 門檻微秒)
TIMEOUT_US = 3000


def measure(gpio, a, b, method):
    """A 膜接地，看 B 膜會不會被拉低。兩片膜被壓在一起時才應該會。

    pull1 / pull2：B 膜用一個 / 兩個內部上拉電阻撐高，回傳 1 = 被拉低
    time：先把 B 膜充到 3.3V 再放開，回傳掉到低電位花了幾微秒 (按住時很快)
    """
    gpio.output(a[0], 0)
    gpio.output(a[1], 0)
    if method != "time":
        gpio.input(b[0], PULL_UP)
        gpio.input(b[1], PULL_UP if method == "pull2" else PULL_NONE)
        time.sleep(0.002)
        return int(gpio.read(b[0]) == 0)

    for pin in b:
        gpio.pull(pin, PULL_NONE)
        gpio.output(pin, 1)
    time.sleep(0.0002)
    gpio.input(b[1])
    gpio.input(b[0])
    start = time.perf_counter()
    while gpio.read(b[0]):
        if time.perf_counter() - start > TIMEOUT_US / 1e6:
            return TIMEOUT_US
    return (time.perf_counter() - start) * 1e6


def contact(gpio, a, b, mode):
    method, swap, threshold = mode
    if swap:
        a, b = b, a
    if method != "time":
        return measure(gpio, a, b, method) == 1
    return sorted(measure(gpio, a, b, method) for _ in range(5))[2] < threshold


class Touch:
    def __init__(self, lcd, use_adc=True):
        if not (config.PLATE_A and config.PLATE_B):
            raise SystemExit("還沒設定觸控腳位，請先執行：python3 find_touch.py")
        self.lcd, self.gpio = lcd, lcd.gpio
        self.a = [config.PINS[n] for n in config.PLATE_A]
        self.b = [config.PINS[n] for n in config.PLATE_B]
        self.mode = getattr(config, "TOUCH_MODE", None) or DEFAULT_MODE
        self.spi = None
        if use_adc:
            import spidev
            self.spi = spidev.SpiDev()
            self.spi.open(config.SPI_BUS, config.SPI_DEVICE)
            self.spi.max_speed_hz = 1_000_000
        self.cal = json.loads(CAL_FILE.read_text()) if CAL_FILE.exists() else None

    def _adc(self, channel):
        r = self.spi.xfer2([1, (8 + channel) << 4, 0])
        return ((r[1] & 3) << 8) | r[2]

    def _contact(self):
        return contact(self.gpio, self.a, self.b, self.mode)

    def _axis(self, drive, sense, channel):
        """在 drive 膜兩端加 3.3V，從 sense 膜量分壓，取中位數去雜訊。"""
        g = self.gpio
        for pin in sense:
            g.input(pin, PULL_NONE)
        g.output(drive[0], 1)
        g.output(drive[1], 0)
        time.sleep(0.0005)
        return sorted(self._adc(channel) for _ in range(7))[3]

    def _side(self, drive, sense):
        """不用 ADC 判斷按在 drive 膜的哪一端：1 靠近 drive[0]，-1 靠近 drive[1]，0 在中間。

        兩端分別接 3.3V 和 0V，按下處的電壓和位置成正比，GPIO 輸入剛好能分辨高或低。
        正反方向各量一次，兩次都同高或同低就代表在中間。
        """
        g, bits = self.gpio, []
        for level in (1, 0):
            for pin in sense:
                g.input(pin, PULL_NONE)
            g.output(drive[0], level)
            g.output(drive[1], 1 - level)
            time.sleep(0.001)
            bits.append(sum(g.read(sense[0]) for _ in range(5)) >= 3)
        return bits[0] - bits[1]

    def zone(self):
        """回傳 (A 膜的端, B 膜的端)，各為 1 / 0 / -1；沒按則回傳 None。"""
        try:
            if not self._contact():
                return None
            result = self._side(self.a, self.b), self._side(self.b, self.a)
            return result if self._contact() else None
        finally:
            self.lcd.claim_bus()

    def pressed(self):
        try:
            return self._contact()
        finally:
            self.lcd.claim_bus()

    def raw(self):
        """回傳 (A, B) 原始 ADC 值；沒按、或量測途中放開則回傳 None。"""
        try:
            if not self._contact():
                return None
            a = self._axis(self.a, self.b, config.ADC_CH_B)
            b = self._axis(self.b, self.a, config.ADC_CH_A)
            return (a, b) if self._contact() else None
        finally:
            self.lcd.claim_bus()

    def position(self):
        """回傳螢幕座標 (x, y) 或 None。"""
        if not self.cal or self.cal["rotation"] != config.ROTATION:
            raise RuntimeError("尚未校正，或校正後改過螢幕方向")
        p = self.raw()
        if p is None:
            return None
        x, y = (k[0] * p[0] + k[1] * p[1] + k[2] for k in (self.cal["x"], self.cal["y"]))
        return (min(max(round(x), 0), self.lcd.width - 1),
                min(max(round(y), 0), self.lcd.height - 1))

    def calibrate(self, raws, points):
        """用三個點解仿射轉換，X/Y 對調或方向相反都會自動修正。"""
        (a0, b0), (a1, b1), (a2, b2) = raws
        det = (a0 - a2) * (b1 - b2) - (a1 - a2) * (b0 - b2)
        if abs(det) < 10_000:
            raise ValueError("三點的 ADC 值太接近，請檢查 MCP3008 接線")

        def solve(v0, v1, v2):
            p = ((v0 - v2) * (b1 - b2) - (v1 - v2) * (b0 - b2)) / det
            q = ((a0 - a2) * (v1 - v2) - (a1 - a2) * (v0 - v2)) / det
            return [p, q, v2 - p * a2 - q * b2]

        self.cal = {"rotation": config.ROTATION,
                    "x": solve(*(p[0] for p in points)),
                    "y": solve(*(p[1] for p in points))}
        CAL_FILE.write_text(json.dumps(self.cal))
