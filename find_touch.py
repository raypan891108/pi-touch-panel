"""第二步：找出觸控和哪幾條 LCD 訊號共用，並測試按壓。不需要 ADC。

同一片電阻膜的兩端只隔幾百歐姆：把一端拉低，另一端即使有上拉也會變低。
執行期間螢幕會變白或變空白，這是正常的。
"""
import itertools
import pathlib
import re
import time

import config
from gpio import GPIO, PULL_UP
from lcd import LCD
from touch import contact, measure

CONFIG_FILE = pathlib.Path(__file__).with_name("config.py")


def find_pairs(gpio):
    names = [n for n in config.PINS if n != "RST"]
    pins = config.PINS

    def pulls_low(driver, other):
        for n in names:
            gpio.input(pins[n], PULL_UP)
        gpio.output(pins[driver], 0)
        time.sleep(0.001)
        return gpio.read(pins[other]) == 0

    return [(a, b) for a, b in itertools.combinations(names, 2)
            if pulls_low(a, b) and pulls_low(b, a)]


METHODS = [(m, swap) for m in ("pull2", "pull1", "time") for swap in (False, True)]


def plates(pairs):
    return [[config.PINS[n] for n in pair] for pair in pairs]


def sample(gpio, pairs, seconds):
    """輪流用每種方法量測，回傳 {方法: [量測值…]}。"""
    a, b = plates(pairs)
    data = {k: [] for k in METHODS}
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        for method, swap in METHODS:
            pair = (b, a) if swap else (a, b)
            data[method, swap].append(measure(gpio, *pair, method))
        time.sleep(0.01)
    return data


def choose(rest, press):
    """印出比較表，回傳最能分辨「沒按」和「按住」的 mode，都分不開則回傳 None。"""
    best, best_ratio = None, 0
    print("\n    方法         沒按      按住")
    for method, swap in METHODS:
        r, p = sorted(rest[method, swap]), sorted(press[method, swap])
        label = method + (" 反向" if swap else " 正向")
        if method == "time":
            low, mid = r[len(r) // 10], p[len(p) // 2]
            print(f"    {label}   {low:6.0f}us  {mid:6.0f}us")
            ratio = low / max(mid, 1)
            if ratio >= 2 and low - mid >= 5 and ratio > best_ratio:
                best = (method, swap, round((low * max(mid, 1)) ** 0.5, 1))
                best_ratio = ratio
        else:
            r, p = sum(r) / len(r), sum(p) / len(p)
            print(f"    {label}  {r:6.0%}    {p:6.0%}")
            if r <= 0.05 and p >= 0.6 and best is None:   # 排在前面的最單純可靠，優先採用
                best, best_ratio = (method, swap, 0), float("inf")
    return best


def live_test(gpio, pairs, mode, seconds=10):
    """回傳 (按下次數, 放開次數)，每次狀態改變都會印出來。"""
    a, b = plates(pairs)
    counts, last = {True: 0, False: 0}, None
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        now = contact(gpio, a, b, mode)
        if now != last:
            print("    按下" if now else "    放開", flush=True)
            counts[now] += 1
            last = now
        time.sleep(0.03)
    return counts[True], counts[False]


def save(pairs, mode):
    text = CONFIG_FILE.read_text(encoding="utf-8")
    for name, value in (("PLATE_A", pairs[0]), ("PLATE_B", pairs[1]), ("TOUCH_MODE", mode)):
        line = f"{name} = {value}"
        text, n = re.subn(rf"^{name} = .*$", line, text, flags=re.M)
        if n == 0:
            text = text.rstrip("\n") + f"\n{line}\n"
    CONFIG_FILE.write_text(text, encoding="utf-8")


def run(gpio):
    print("[1/4] 找觸控腳位，請不要碰螢幕…")
    time.sleep(2)
    pairs = find_pairs(gpio)
    print("找到的配對：", pairs or "無")
    if not pairs:
        print("\n結果 A：沒有找到觸控面板。\n"
              "請看板子背面：MAR3502 沒有觸控，MAR3501 才有。")
        return
    if len(pairs) != 2 or len(set(sum(pairs, ()))) != 4:
        print("\n結果 B：配對數量不對，應該剛好兩組、四條不同的線。\n"
              "請確認沒有東西壓著螢幕、線沒有互相碰到，再跑一次。")
        return

    for n in config.PINS:
        if n != "RST":
            gpio.input(config.PINS[n], PULL_UP)
    print("\n[2/4] 量測「沒按」的狀態 3 秒，請不要碰螢幕…")
    rest = sample(gpio, pairs, 3)
    print("\n[3/4] 現在用指甲用力按住螢幕中央，不要放開…（3 秒後開始量，量 4 秒）")
    time.sleep(3)
    press = sample(gpio, pairs, 4)
    print("可以放開了。")

    mode = choose(rest, press)
    if mode is None:
        always = all(sum(rest[m, s]) > 0.9 * len(rest[m, s])
                     for m, s in METHODS if m != "time")
        if always:
            print("\n結果 D：沒按時兩片膜就已經導通，可能是面板被壓住，或線路短路。")
        else:
            print("\n結果 E：按住和沒按量起來一樣，請更用力再跑一次。")
        print("請把上面整張表貼給 Claude。")
        return

    print(f"\n採用的方法：{mode}")
    print("[4/4] 接下來 10 秒，請按、放開螢幕好幾次…")
    down, up = live_test(gpio, pairs, mode)
    if down and up:
        save(pairs, mode)
        print(f"\n結果 C：觸控正常，偵測到按下 {down} 次，設定已自動寫入 config.py。\n"
              "接著執行：python3 demo_touch.py --no-adc")
    else:
        print("\n結果 F：量測時分得開，實測時卻不會變化。請把以上全部內容貼給 Claude。")


def main():
    gpio = GPIO()
    gpio.output(config.PINS["RST"], 0)      # 測試期間讓螢幕停在重置狀態
    try:
        run(gpio)
    finally:
        LCD(gpio).close()                   # 還原腳位並重新初始化螢幕


if __name__ == "__main__":
    main()
