# Pi Touch Panel

[繁體中文](README.md) | **English**

A desktop touch panel built from a Raspberry Pi 4 Model B and a MAR3501 3.5-inch display (Arduino-style shield, 8-bit parallel), written entirely in Python.

![Panel preview](panel_preview.png)

- Shows your PC's GPU, CPU and memory, plus Claude and Codex usage
- Runs PC shortcuts, wakes the PC, checks the network, and restarts or shuts down the Pi
- Drives the display directly, with no kernel driver; the touch menu needs no separate ADC

For first-time setup, follow steps 1, 2, 3 and 5 in order. Step 4 is optional.

> The panel and the scripts display Traditional Chinese only. The [on-screen text](#on-screen-text) table translates the parts you need.

## 1. Wiring (shut down and unplug first)

![Wiring diagram](wiring.svg)

| Display | Pi physical pin | GPIO (BCM) |
|---|---|---|
| 5V | 2 | 5V power |
| GND | 6 | Ground |
| **LCD_RD** | **4** | **5V, not a GPIO** |
| LCD_D0 | 36 | 16 |
| LCD_D1 | 11 | 17 |
| LCD_D2 | 12 | 18 |
| LCD_D3 | 35 | 19 |
| LCD_D4 | 38 | 20 |
| LCD_D5 | 40 | 21 |
| LCD_D6 | 15 | 22 |
| LCD_D7 | 16 | 23 |
| LCD_RS | 18 | 24 |
| LCD_WR | 22 | 25 |
| LCD_CS | 37 | 26 |
| LCD_RST | 13 | 27 |

Leave the shield's 3V3 and SD_* pins unconnected.

- **RD is tied to 5V**: the display only outputs data while RD is low, so holding it high keeps it from driving voltage into the Pi. **Never connect any other signal line to 5V.**
- **Pins left free**: I2C (GPIO 2, 3), UART (14, 15) and SPI0 (7–11). SPI0 is reserved for the optional MCP3008.
- To use different pins, move the wires, then edit `PINS` in `config.py`.
- Keep the jumper wires short. Under 15 cm is more reliable.

## 2. Light up the display

**If this SD card already uses the `mar3501` fbtft overlay**, disable that kernel driver on the Pi first. Both would fight over the same pins:

```bash
sudo sed -i 's/^dtoverlay=mar3501/#&/' /boot/firmware/config.txt
sudo reboot
```

To go back to the overlay, remove the `#` at the start of that line and reboot.

Copy the whole folder to the Pi, then run this on the Pi:

```bash
sudo apt install python3-pil python3-spidev
python3 demo_lcd.py
```

You should see red, green, blue, color bars and `Hello Pi 4`, in that order.

| Symptom | What to do |
|---|---|
| All white or all black | Check CS, RS, WR and RST, then set `CONTROLLER` to `ST7796` or `GENERIC` |
| Solid colors are fine but the color bars are garbled | Run `python3 diagnose.py`; the most likely cause is D6 and D7 swapped |
| Noise all over | Check the order of D0–D7, shorten the wires, or set `BUS_DELAY = 5` |
| Red and blue swapped | `BGR = False` |
| Colors look like a film negative | `INVERT = True` |
| `/dev/gpiomem` not found, or permission denied | Make sure your user is in the `gpio` group, or run with `sudo` |

## 3. Find the touch pins (no ADC needed)

The MAR3501 has touch; the MAR3502 does not. If the back of your board says MAR3502, steps 3 to 5 do not apply.

```bash
python3 find_touch.py
```

Do not touch the screen until the script asks you to. On success (`結果 C`) it writes the settings to `config.py`. Then run:

```bash
python3 demo_touch.py --no-adc
```

The screen turns green while pressed and red when released.

## 4. Read touch coordinates (optional, needs an MCP3008)

The panel does not need this step. The Pi has no analog input, so this ADC is only required for exact touch coordinates, for example for drawing.

| MCP3008 | Connect to |
|---|---|
| VDD (16), VREF (15) | 3.3V, physical pin 1 (**never 5V**) |
| AGND (14), DGND (9) | GND, physical pin 9 |
| CLK (13) | Physical pin 23 (GPIO 11) |
| DOUT (12) | Physical pin 21 (GPIO 9) |
| DIN (11) | Physical pin 19 (GPIO 10) |
| CS (10) | Physical pin 24 (GPIO 8) |
| CH0 (1), CH1 (2) | The two LCD lines that `find_touch.py` prints |

```bash
sudo raspi-config nonint do_spi 0
python3 demo_touch.py
```

The first run asks you to press three crosses to calibrate. After that it is a small drawing pad: pick a color at the top, and tap the gray box to clear.

## 5. The touch panel

Six pages: PC status, AI usage, PC shortcuts, wake PC, network status and Pi power. No MCP3008 is needed.

- **Tap the top-right corner**: opens the menu; then tap one of the four corner tiles. It closes by itself after 15 seconds without input.
- **Tap anywhere else**: goes to the next page. On the shortcuts page it runs that tile's action instead, so leave that page through the menu.
- **Long press**: runs the page's action.

### On the PC (Windows)

1. Open PowerShell **as administrator** and add a firewall rule that only lets the Pi connect. Replace `PI_IP` with the Pi's address; run `hostname -I` on the Pi to find it:

   ```powershell
   New-NetFirewallRule -DisplayName "Pi Panel" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -RemoteAddress PI_IP
   ```

2. Run this in the `pc_agent` folder:

   ```powershell
   python agent.py --allow PI_IP --control
   ```

   If you do not want shortcuts, leave out `--control`. The agent can then only read status, not control the PC.

`agent.py` refuses any device not listed in `--allow`. To remove the firewall rule: `Remove-NetFirewallRule -DisplayName "Pi Panel"`.

### On the Raspberry Pi

1. Copy `panel_local.example.py` to `panel_local.py` and fill in the PC's IP and MAC addresses. This file is not committed to git.
2. To use shortcuts, run the agent once with `--control`, then copy `pc_agent/panel_key.txt` from the PC into the panel folder on the Pi.
3. Run:

```bash
sudo apt install python3-pil fonts-noto-cjk
python3 test_corners.py     # only needed once
python3 panel.py
```

Screen rotation and long-press time are in `panel_config.py`. If the picture is upside down, set `ROTATION` to 270 and run `test_corners.py` again.

When you update the code, **do not overwrite `config.py` on the Pi**: it holds the touch settings written in step 3. Also keep `panel_local.py`, `panel_key.txt` and `touch_zone.json`.

### AI usage

The PC checks usage every 5 minutes and stops when the panel is not running. It calls the official `claude` and Codex programs, which use their own sign-ins. It does not read credentials or send any prompts. To test it on its own, run this in `pc_agent`:

```powershell
python usage.py
```

If it says `請在桌機登入 claude`, run `claude auth login` once on the PC. The desktop app and the command line have separate sign-ins.

### PC shortcuts

- Built in: lock, mute, turn off the screen, and sleep (must be held).
- Custom: edit `pc_agent/shortcuts.json`, then restart `agent.py`. `open` can be a program, file, folder or URL. Add `"hold": true` to require a long press.
- The panel can only send an action's ID, never a command. Every request is signed with the key, expires after 30 seconds, and cannot be reused.
- Anyone with `panel_key.txt` can sign shortcut requests, so do not share it. To replace it, delete the file, restart `agent.py`, and copy the new one to the Pi.

### Requirements for waking the PC

- Wake-on-LAN is enabled in the BIOS. The name varies by vendor; "Power On By PCI-E" is common.
- In Windows Device Manager, open the wired network adapter → Power Management and check "Allow this device to wake the computer".
- The PC uses a wired connection, and the Pi and the PC are on the same local network.
- If it does not wake from a full shutdown, turn off "Fast startup" in Windows and try again.

### Troubleshooting

| Symptom | What to do |
|---|---|
| Always shows `桌機離線` (PC offline) | Check that `agent.py` is running, `--allow` is the Pi's IP, the firewall rule exists, and `PC_IP` is correct |
| Noise in the background | Run `python3 test_background.py` and follow its conclusion |
| Goes offline some time later | The PC's or the Pi's IP may have changed; give both a fixed IP in your router |
| Shows `密鑰不符` (key mismatch) or `找不到 panel_key.txt` (file not found) | Copy `panel_key.txt` from the PC to the Pi again |
| Shows `兩台電腦時間不一致` (clocks differ) | Turn on automatic time sync on both |
| The wrong corner responds | Run `python3 test_corners.py` again |
| Shows `權限不足` (not permitted) | `sudo` asks for a password on your account, so the panel cannot restart the Pi |

The network page pings `1.1.1.1` and looks up `github.com` in DNS every 5 seconds to tell whether the internet is reachable.

### On-screen text

| Chinese | English |
|---|---|
| 選單 / 更多 / 返回 | Menu / More / Back |
| 桌機狀態 | PC status |
| AI 用量：5 小時 / 本週 / 重置 | AI usage: 5-hour / this week / resets |
| 桌機快捷鍵 | PC shortcuts |
| 鎖定電腦 / 靜音切換 / 關閉螢幕 / 睡眠 | Lock / Toggle mute / Turn off screen / Sleep |
| 檔案總管 / 計算機 | File Explorer / Calculator |
| 喚醒桌機 | Wake PC |
| 網路狀態 | Network status |
| 樹莓派電源 | Pi power |
| 按住執行 | Hold to run |
| 左上 / 右上 / 左下 / 右下 | Top left / top right / bottom left / bottom right |
| 按下 / 放開 | Pressed / released |
| 結果 C (`find_touch.py`), 結果 O (`test_corners.py`) | Success; any other result letter is a failure |

## Files

| File | Purpose |
|---|---|
| `config.py` | Wiring, display and touch settings |
| `panel_config.py`, `panel_local.py` | Panel settings; the second holds this device's own values |
| `gpio.py`, `lcd.py`, `touch.py` | GPIO, display and touch drivers |
| `demo_lcd.py`, `find_touch.py`, `demo_touch.py` | Scripts for steps 2 to 4 |
| `diagnose.py`, `test_background.py` | Find the cause of a garbled picture or background noise |
| `test_corners.py` | Learns and tests the four corners |
| `panel.py`, `pages.py`, `monitor.py` | Panel main program, pages, background checks |
| `pc_agent/` | The program that runs on the Windows PC |

## License

Released under the MIT License: you may use, modify, distribute and sell it, as long as you keep the copyright and license notice. The software is provided as is, without warranty. The English [LICENSE](LICENSE) is binding; a [Traditional Chinese translation](LICENSE.zh-TW.md) is provided for reference.
