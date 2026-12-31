# Pi Touch Panel

**繁體中文** | [English](README.en.md)

用 Raspberry Pi 4 Model B 和 MAR3501 3.5 吋螢幕（Arduino 規格，8 位元並列）做的桌上觸控面板，全部用 Python 寫成。

![面板預覽](panel_preview.png)

- 顯示桌機的 GPU、CPU、記憶體，以及 Claude 和 Codex 的用量
- 從面板執行桌機快捷鍵、喚醒桌機、查看網路、重開或關閉樹莓派
- 直接驅動螢幕，不需要核心驅動；觸控選單不需要另外買 ADC

第一次使用請依序做第 1、2、3、5 步，第 4 步可以跳過。

## 1. 接線（先關機、拔電源）

![接線圖](wiring.svg)

| 螢幕板 | Pi 實體腳位 | GPIO (BCM) |
|---|---|---|
| 5V | 2 | 5V 電源 |
| GND | 6 | 接地 |
| **LCD_RD** | **4** | **5V，不接 GPIO** |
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

板子上的 3V3 和 SD_* 腳位先不接。

- **RD 固定接 5V**：螢幕只有在 RD 為低電位時才會輸出資料，固定拉高就不會往 Pi 送電壓。**其他訊號線絕對不要接 5V**。
- **避開的腳位**：I2C (GPIO 2、3)、UART (14、15)、SPI0 (7–11)。SPI0 留給觸控用的 MCP3008。
- 想換腳位時，改接線，再改 `config.py` 的 `PINS`。
- 杜邦線盡量短，15 公分以內較穩定。

## 2. 點亮螢幕

**這張 SD 卡如果用過 `mar3501` 的 fbtft overlay**，先在 Pi 上停用那個核心驅動。兩邊會搶同一組腳位：

```bash
sudo sed -i 's/^dtoverlay=mar3501/#&/' /boot/firmware/config.txt
sudo reboot
```

要改回 overlay 時，把那一行開頭的 `#` 刪掉再重開機。

把整個資料夾複製到 Pi，在 Pi 上執行：

```bash
sudo apt install python3-pil python3-spidev
python3 demo_lcd.py
```

應該依序看到紅、綠、藍、色條和 `Hello Pi 4`。

| 現象 | 處理方式 |
|---|---|
| 全白或全黑 | 檢查 CS、RS、WR、RST，再把 `CONTROLLER` 改成 `ST7796` 或 `GENERIC` |
| 紅綠藍正常，但色條花屏 | 執行 `python3 diagnose.py`，最可能是 D6、D7 接反 |
| 整片雜點 | 檢查 D0–D7 順序，縮短杜邦線，或設 `BUS_DELAY = 5` |
| 紅藍顛倒 | `BGR = False` |
| 顏色像底片 | `INVERT = True` |
| 找不到 `/dev/gpiomem` 或權限不足 | 確認使用者在 `gpio` 群組，或用 `sudo` 執行 |

## 3. 找出觸控腳位（不需要 ADC）

MAR3501 有觸控，MAR3502 沒有。如果背面印的是 MAR3502，第 3 到 5 步不適用。

```bash
python3 find_touch.py
```

先不要碰螢幕，等程式要求時再按。偵測成功會自動寫入 `config.py`，然後執行：

```bash
python3 demo_touch.py --no-adc
```

按住變綠，放開變紅。

## 4. 讀觸控座標（選用，需要 MCP3008）

面板不需要這一步。Pi 沒有類比輸入，要知道按下的精確座標（例如畫圖）才需要這顆 ADC。

| MCP3008 | 接到 |
|---|---|
| VDD (16)、VREF (15) | 3.3V，實體 1（**不可接 5V**） |
| AGND (14)、DGND (9) | GND，實體 9 |
| CLK (13) | 實體 23 (GPIO 11) |
| DOUT (12) | 實體 21 (GPIO 9) |
| DIN (11) | 實體 19 (GPIO 10) |
| CS (10) | 實體 24 (GPIO 8) |
| CH0 (1)、CH1 (2) | 照 `find_touch.py` 印出的說明，並接到那兩條 LCD 線 |

```bash
sudo raspi-config nonint do_spi 0
python3 demo_touch.py
```

第一次會要求按三個十字校正，之後就是小畫板：上方選顏色，灰色格是清除。

## 5. 觸控面板

六頁：桌機狀態、AI 用量、桌機快捷鍵、喚醒桌機、網路狀態、樹莓派電源。不需要 MCP3008。

- **點右上角**：開啟選單，再點四個角落的其中一格。15 秒沒操作會自動關閉。
- **點其他地方**：換下一頁。快捷鍵頁是執行那一格的動作，要從選單離開。
- **長按**：執行該頁的動作。

### 桌機端 (Windows)

1. 用**系統管理員**開 PowerShell，設定防火牆只讓樹莓派連線（`樹莓派IP` 換成實際的 IP，在 Pi 上執行 `hostname -I` 可以查到）：

   ```powershell
   New-NetFirewallRule -DisplayName "Pi Panel" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -RemoteAddress 樹莓派IP
   ```

2. 在 `pc_agent` 資料夾執行：

   ```powershell
   python agent.py --allow 樹莓派IP --control
   ```

   不需要快捷鍵時，拿掉 `--control`，它就只能讀狀態，不能控制電腦。

`agent.py` 會拒絕 `--allow` 以外的裝置。要移除防火牆規則：`Remove-NetFirewallRule -DisplayName "Pi Panel"`。

### 樹莓派端

1. 把 `panel_local.example.py` 複製成 `panel_local.py`，填入桌機的 IP 和 MAC。這個檔案不會提交到 git。
2. 要用快捷鍵的話，桌機第一次用 `--control` 執行後，把 `pc_agent/panel_key.txt` 複製到 Pi 的面板資料夾。
3. 執行：

```bash
sudo apt install python3-pil fonts-noto-cjk
python3 test_corners.py     # 只需要做一次
python3 panel.py
```

螢幕方向、長按秒數在 `panel_config.py`。畫面上下顛倒就把 `ROTATION` 改成 270，再重新執行 `test_corners.py`。

更新程式時，**不要覆蓋 Pi 上的 `config.py`**，裡面有第 3 步寫入的觸控設定。也要保留 `panel_local.py`、`panel_key.txt` 和 `touch_zone.json`。

### AI 用量

桌機每 5 分鐘查一次，面板關掉就停止查詢。它呼叫官方的 `claude` 和 Codex 程式，使用它們自己的登入；不會讀取憑證，也不會送出對話。要單獨測試，在 `pc_agent` 資料夾執行：

```powershell
python usage.py
```

顯示「請在桌機登入 claude」時，在桌機執行一次 `claude auth login`。桌面版 App 的登入和命令列是分開的。

### 桌機快捷鍵

- 內建：鎖定電腦、靜音切換、關閉螢幕、睡眠（要按住）。
- 自訂：編輯 `pc_agent/shortcuts.json` 後重新啟動 `agent.py`。`open` 可以是程式、檔案、資料夾或網址；加上 `"hold": true` 就要按住才執行。
- 面板只能送出動作的編號，不能送指令。每次都用密鑰簽章，30 秒後失效，也不能重複使用。
- `panel_key.txt` 等於快捷鍵的鑰匙，不要傳給別人。要換新的就刪掉它，重新啟動 `agent.py`，再複製一次到 Pi。

### 喚醒桌機的前提

- 主機板 BIOS 開啟 Wake-on-LAN（各廠名稱不同，常見的有 Power On By PCI-E）。
- Windows 裝置管理員 → 有線網卡 → 電源管理 → 勾選「允許這個裝置喚醒電腦」。
- 桌機接有線網路，Pi 和桌機在同一個內網。
- 從關機狀態叫不醒時，關閉 Windows 的「快速啟動」再試。

### 常見問題

| 現象 | 處理方式 |
|---|---|
| 一直顯示「桌機離線」 | 確認 `agent.py` 在執行、`--allow` 是 Pi 的 IP、防火牆規則有加、`PC_IP` 正確 |
| 背景有雜點 | 執行 `python3 test_background.py`，照它的結論調整 |
| 之後突然離線 | 桌機或 Pi 的 IP 可能變了，在路由器把兩台設成固定 IP |
| 顯示「密鑰不符」或「找不到 panel_key.txt」 | 重新把桌機的 `panel_key.txt` 複製到 Pi |
| 顯示「兩台電腦時間不一致」 | 兩邊都開啟自動對時 |
| 點到的角落不對 | 重新執行 `python3 test_corners.py` |
| 顯示「權限不足」 | 你的帳號執行 `sudo` 需要密碼，所以面板不能重開機 |

網路頁每 5 秒會 ping 一次 `1.1.1.1` 並查詢 `github.com` 的 DNS，用來判斷外網是否正常。

## 檔案

| 檔案 | 用途 |
|---|---|
| `config.py` | 接線、螢幕和觸控設定 |
| `panel_config.py`、`panel_local.py` | 面板設定；後者是這台裝置自己的值 |
| `gpio.py`、`lcd.py`、`touch.py` | GPIO、螢幕和觸控驅動 |
| `demo_lcd.py`、`find_touch.py`、`demo_touch.py` | 第 2 到 4 步的程式 |
| `diagnose.py`、`test_background.py` | 找出花屏和背景雜點的原因 |
| `test_corners.py` | 學習並測試四個角落 |
| `panel.py`、`pages.py`、`monitor.py` | 面板主程式、頁面、背景查詢 |
| `pc_agent/` | 在 Windows 桌機上執行的程式 |

## 授權

本專案採用 MIT 授權：可以自由使用、修改、散布和商業使用，但要保留著作權和授權聲明。軟體依現狀提供，不附任何擔保。以[英文版](LICENSE)為準，另有[繁體中文翻譯](LICENSE.zh-TW.md)供參考。
