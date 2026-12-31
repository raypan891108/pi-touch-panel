"""直接讀寫 Raspberry Pi 4 (BCM2711) 的 GPIO 暫存器。

RPi.GPIO / gpiozero 每次只改一支腳，刷整個螢幕太慢；這裡一次寫入就能改多支腳。
"""
import glob
import mmap
import os

# 暫存器位址 / 4 (以 32-bit 為單位的索引)
GPFSEL0 = 0x00 // 4    # 腳位功能，每支腳 3 bits
GPSET0 = 0x1C // 4     # 寫 1 的位元輸出高電位
GPCLR0 = 0x28 // 4     # 寫 1 的位元輸出低電位
GPLEV0 = 0x34 // 4     # 讀取目前電位
GPPUPPDN0 = 0xE4 // 4  # 上下拉，每支腳 2 bits (BCM2711 專用)

PULL_NONE, PULL_UP, PULL_DOWN = 0, 1, 2


def check_kernel_driver():
    """舊專案的 fb_ili9486 核心驅動會搶同一組腳位，兩邊不能同時用。"""
    for path in glob.glob("/sys/class/graphics/fb*/name"):
        with open(path) as f:
            if f.read().strip() == "fb_ili9486":
                raise SystemExit("核心驅動 fb_ili9486 正在使用螢幕。請在 /boot/firmware/config.txt 的 "
                                 "dtoverlay=mar3501 前面加 #，重新開機後再執行。")


class GPIO:
    def __init__(self):
        check_kernel_driver()
        fd = os.open("/dev/gpiomem", os.O_RDWR | os.O_SYNC)
        try:
            self._map = mmap.mmap(fd, 4096)
        finally:
            os.close(fd)
        self.reg = memoryview(self._map).cast("I")

    def _field(self, base, pin, width, value):
        per_reg = 32 // width
        idx, shift = base + pin // per_reg, (pin % per_reg) * width
        mask = (1 << width) - 1
        self.reg[idx] = (self.reg[idx] & ~(mask << shift) & 0xFFFFFFFF) | (value << shift)

    def pull(self, pin, mode):
        self._field(GPPUPPDN0, pin, 2, mode)

    def output(self, pin, level):
        self.write(pin, level)          # 先決定電位再切成輸出，避免瞬間毛刺
        self._field(GPFSEL0, pin, 3, 1)

    def input(self, pin, pull=PULL_NONE):
        self._field(GPFSEL0, pin, 3, 0)
        self.pull(pin, pull)

    def write(self, pin, level):
        self.reg[GPSET0 if level else GPCLR0] = 1 << pin

    def read(self, pin):
        return (self.reg[GPLEV0] >> pin) & 1

    def close(self):
        self.reg.release()
        self._map.close()
