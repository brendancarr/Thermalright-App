# Thermalright AX120 Digital — Windows Tray Controller

Controls the LED display on your Thermalright AX120 Digital CPU cooler from Windows, showing real-time CPU/GPU temperatures and load percentages. Built using reverse-engineered USB HID protocol — no official SDK required.

Developed and tested on an Intel Core Ultra 7 265K (Arrow Lake) with Intel integrated graphics on Windows 11 25H2.

---

## Features

- Displays CPU temperature, CPU usage %, GPU usage % on the cooler's 7-segment LED display
- Cycles through metrics automatically, with configurable dwell time per metric
- Temperature-based colour gradient (blue → green → amber → red) or manual colour selection
- Runs in the system tray — minimal footprint once started
- Works entirely via built-in Windows performance counters — no third-party drivers or DLLs needed
- Compatible with discrete Nvidia GPUs for GPU temperature (via `nvidia-smi`)
- Gracefully skips unavailable metrics (e.g. GPU temp on integrated graphics)

---

## Requirements

- Windows 10/11
- Python 3.10+
- **Must be run as Administrator** (required for HID device access)

### Python dependencies

```
pip install hidapi numpy pystray pillow
```

| Package   | Purpose                               |
|-----------|---------------------------------------|
| `hidapi`  | USB HID communication with the cooler |
| `numpy`   | 7-segment digit rendering             |
| `pystray` | System tray icon                      |
| `pillow`  | Tray icon image generation            |

> Note: install `hidapi`, not `hid` — they are different packages and only `hidapi` works correctly.

---

## Usage

```
python thermalright_lcd_windows.py
```

The app will prompt for Administrator privileges automatically via UAC.

1. Click **Connect** to open the USB HID device
2. Choose your display mode — **Cycle all** rotates through all available metrics
3. Set the colour mode (temperature gradient or a fixed manual colour)
4. Click **Start**
5. Optionally click **⬇ Tray** to minimise to the system tray

---

## Device

| Property    | Value                        |
|-------------|------------------------------|
| USB VID     | `0x0416` (Nuvoton)           |
| USB PID     | `0x8001`                     |
| HID Usage   | Page `0xff00`, Usage `0x0001`|
| LEDs        | 84 total                     |
| Protocol    | Raw HID, 65-byte packets     |

### LED map (verified via manual scan)

| LED(s)  | Function                        |
|---------|---------------------------------|
| 2       | CPU indicator                   |
| 4       | GPU indicator                   |
| 6       | °C symbol                       |
| 7       | °F symbol                       |
| 8       | % symbol                        |
| 9–15    | Digit 1 (leftmost), segments a–g|
| 16–22   | Digit 2 (middle), segments a–g  |
| 23–29   | Digit 3 (rightmost), segments a–g|

### Packet format

Each HID write is 65 bytes: 1 report ID byte (`0x00`) followed by 64 data bytes.

- **Packet 0:** report ID + 20-byte magic header + first 44 bytes of LED data
- **Packets 1–4:** report ID + next 64 bytes of LED data each

Each LED is encoded as 3 bytes (R, G, B). 84 LEDs × 3 bytes = 252 bytes total, sent across 5 packets.

Magic header:
```
da db dc dd 00 00 00 00 00 00 00 00 00 00 00 00 fc 00 00 ff
```

---

## Metrics

All metrics use built-in Windows APIs — no third-party monitoring software required.

| Metric    | Source                                                                            |
|-----------|-----------------------------------------------------------------------------------|
| CPU Temp  | `MSAcpi_ThermalZoneTemperature` (WMI, root/WMI)                                   |
| CPU Usage | `Win32_Processor.LoadPercentage` (WMI)                                            |
| GPU Usage | `Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine`, `*_3D*` engines (WMI) |
| GPU Temp  | `nvidia-smi` (Nvidia only — skipped if unavailable)                               |

> **Arrow Lake note:** LibreHardwareMonitor does not fully support Intel Core Ultra (Arrow Lake) CPUs. This app intentionally avoids LHM entirely and uses WMI ACPI thermal zones instead, which works reliably on Arrow Lake. No DLLs or third-party drivers are required.

---

## Auto-start on boot

To run automatically at login without a UAC prompt each time:

1. Open **Task Scheduler**
2. Create a new task with **"Run with highest privileges"** checked
3. Set the trigger to **"At log on"**
4. Set the action to run `python.exe` with the full path to `thermalright_lcd_windows.py` as the argument

---

## Credits

Protocol reverse-engineered with reference to:
- [MathieuxHugo/digital_thermal_right_lcd](https://github.com/MathieuxHugo/digital_thermal_right_lcd) — original Linux implementation
- [Ushan-destiny/Thermalright-LCD-Windows](https://github.com/Ushan-destiny/Thermalright-LCD-Windows) — Windows port reference
- [JasonShiao/thermalright_digital_lcd](https://github.com/JasonShiao/thermalright_digital_lcd) — additional protocol reference

LED positions for the AX120 Digital were mapped manually using the included `led_mapper.py` utility. FUN!
