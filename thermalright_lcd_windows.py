# thermalright_lcd_windows.py
# Windows controller for Thermalright AX120 Digital
# USB HID: VID 0x0416, PID 0x8001
#
# SETUP:
#   pip install hidapi numpy pillow pystray
#   Run as Administrator (UAC prompt appears automatically).

import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
import sys
import os
import ctypes
import subprocess
import numpy as np

# ── Tray icon ─────────────────────────────────────────────────────────────────
try:
    import pystray
    from PIL import Image, ImageDraw
    TRAY_AVAILABLE = True
except ImportError:
    TRAY_AVAILABLE = False

# ── HID ───────────────────────────────────────────────────────────────────────
try:
    import hid
    HID_AVAILABLE = True
except ImportError:
    HID_AVAILABLE = False

# ── Constants ─────────────────────────────────────────────────────────────────
VENDOR_ID      = 0x0416
PRODUCT_ID     = 0x8001
HEADER         = bytes.fromhex('dadbdcdd000000000000000000000000fc0000ff')
NUMBER_OF_LEDS = 84

# Verified LED map for AX120 Digital
LEDS = {
    "cpu_led":    [2],
    "gpu_led":    [4],
    "celsius":    [6],
    "fahrenheit": [7],
    "percent":    [8],
    "digit1":     list(range(9,  16)),
    "digit2":     list(range(16, 23)),
    "digit3":     list(range(23, 30)),
}

# 7-segment masks: segments in order a b c d e f g
#   aaa
#  f   b
#   ggg
#  e   c
#   ddd
DIGIT_MASK = np.array([
    [1, 1, 1, 1, 1, 1, 0],  # 0
    [0, 1, 1, 0, 0, 0, 0],  # 1
    [1, 1, 0, 1, 1, 0, 1],  # 2
    [1, 1, 1, 1, 0, 0, 1],  # 3
    [0, 1, 1, 0, 0, 1, 1],  # 4
    [1, 0, 1, 1, 0, 1, 1],  # 5
    [1, 0, 1, 1, 1, 1, 1],  # 6
    [1, 1, 1, 0, 0, 0, 0],  # 7
    [1, 1, 1, 1, 1, 1, 1],  # 8
    [1, 1, 1, 1, 0, 1, 1],  # 9
    [0, 0, 0, 0, 0, 0, 0],  # blank
])

COLOUR_PRESETS = {
    "Blue":   "0000ff",
    "Cyan":   "00ffff",
    "Green":  "00ff00",
    "Amber":  "ff8c00",
    "Red":    "ff0000",
    "White":  "ffffff",
    "Purple": "8000ff",
    "Pink":   "ff0080",
}

TEMP_GRADIENT = [
    (0,  40,  "0000ff"),
    (40, 60,  "00ff00"),
    (60, 75,  "ff8c00"),
    (75, 999, "ff0000"),
]

# Display cycle modes
CYCLE_MODES = ["CPU Temp", "CPU Usage", "GPU Usage", "GPU Temp"]


# ── Helpers ───────────────────────────────────────────────────────────────────
def _num_to_digits(n, length=3, fill=10):
    if n < 0:
        return [fill] * length
    n = int(round(n))
    digits = []
    while n >= 10:
        digits.insert(0, n % 10)
        n //= 10
    digits.insert(0, n)
    if len(digits) < length:
        digits = [fill] * (length - len(digits)) + digits
    elif len(digits) > length:
        digits = digits[-length:]
    return digits


def _pick_colour(value: float, mode: str, manual: str) -> str:
    if mode == "manual":
        return manual
    for lo, hi, colour in TEMP_GRADIENT:
        if lo <= value < hi:
            return colour
    return "ff0000"


# ── Frame builder ─────────────────────────────────────────────────────────────
def build_frame(value: float, display_mode: str, colour: str) -> list:
    """
    Build 84-LED colour list for the given value and display mode.
    display_mode: one of CYCLE_MODES
    """
    colors = ["000000"] * NUMBER_OF_LEDS

    def light(indices):
        for i in indices:
            colors[i] = colour

    # Set indicator LEDs
    if "CPU" in display_mode:
        light(LEDS["cpu_led"])
    else:
        light(LEDS["gpu_led"])

    if "Temp" in display_mode:
        light(LEDS["celsius"])
    else:
        light(LEDS["percent"])

    # Render digits
    digits = _num_to_digits(int(round(value)), length=3, fill=10)
    for pos, digit in enumerate(digits):
        seg_mask = DIGIT_MASK[digit]
        key = f"digit{pos + 1}"
        for seg_idx, on in enumerate(seg_mask):
            if on:
                colors[LEDS[key][seg_idx]] = colour

    return colors


# ── Packet builder ────────────────────────────────────────────────────────────
def build_packets(colors: list) -> list:
    led_bytes = bytes.fromhex("".join(colors))  # 84 * 3 = 252 bytes
    data0 = HEADER + led_bytes[:44]             # 20 + 44 = 64 bytes
    assert len(data0) == 64
    packets = [bytes([0x00]) + data0]
    rest = led_bytes[44:]
    offset = 0
    while offset < len(rest):
        chunk = rest[offset:offset + 64]
        if len(chunk) < 64:
            chunk = chunk + b'\x00' * (64 - len(chunk))
        packets.append(bytes([0x00]) + chunk)
        offset += 64
    return packets


# ── Temperature / metrics reading ─────────────────────────────────────────────
_metrics_cache = {"cpu_temp": None, "gpu_temp": None, "cpu_usage": None, "gpu_usage": None}
_metrics_lock  = threading.Lock()

def _read_wmi_acpi() -> float | None:
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Get-CimInstance -Namespace root/WMI "
             "-ClassName MSAcpi_ThermalZoneTemperature "
             "| Select-Object -ExpandProperty CurrentTemperature"],
            capture_output=True, text=True, timeout=5
        )
        lines = [l.strip() for l in result.stdout.strip().splitlines() if l.strip().isdigit()]
        if lines:
            return round(max(int(l) for l in lines) / 10.0 - 273.15, 1)
    except Exception:
        pass
    return None

def _read_cpu_usage() -> float | None:
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "(Get-CimInstance -ClassName Win32_Processor "
             "| Measure-Object -Property LoadPercentage -Average).Average"],
            capture_output=True, text=True, timeout=5
        )
        val = result.stdout.strip()
        if val:
            return float(val)
    except Exception:
        pass
    return None

def _read_gpu_usage() -> float | None:
    """Read GPU 3D load via Windows GPU performance counters. Works for Nvidia, AMD, and Intel."""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Get-CimInstance -Namespace root/CIMV2 "
             "-ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine "
             "| Where-Object { $_.Name -like '*_3D*' } "
             "| Measure-Object -Property UtilizationPercentage -Maximum "
             "| Select-Object -ExpandProperty Maximum"],
            capture_output=True, text=True, timeout=8
        )
        val = result.stdout.strip()
        if val:
            return float(val)
    except Exception:
        pass
    return None

def _read_gpu_temp() -> float | None:
    """Try nvidia-smi for Nvidia GPUs; Intel/AMD integrated return None."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5
        )
        val = result.stdout.strip()
        if val.isdigit():
            return float(val)
    except Exception:
        pass
    return None

def update_metrics():
    """Update all metrics in background thread."""
    while True:
        cpu_temp  = _read_wmi_acpi()
        cpu_usage = _read_cpu_usage()
        gpu_usage = _read_gpu_usage()
        gpu_temp  = _read_gpu_temp()  # None for Intel integrated
        with _metrics_lock:
            _metrics_cache["cpu_temp"]  = cpu_temp
            _metrics_cache["cpu_usage"] = cpu_usage
            _metrics_cache["gpu_usage"] = gpu_usage
            _metrics_cache["gpu_temp"]  = gpu_temp
        time.sleep(2)

def get_metric(display_mode: str) -> float | None:
    with _metrics_lock:
        key_map = {
            "CPU Temp":  "cpu_temp",
            "CPU Usage": "cpu_usage",
            "GPU Temp":  "gpu_temp",
            "GPU Usage": "gpu_usage",
        }
        return _metrics_cache.get(key_map.get(display_mode))


# ── HID device ────────────────────────────────────────────────────────────────
class ThermalrightDevice:
    def __init__(self):
        self.device    = None
        self.connected = False

    def connect(self):
        if not HID_AVAILABLE:
            raise RuntimeError("hidapi not installed — run: pip install hidapi")
        try:
            self.device = hid.device()
            self.device.open(VENDOR_ID, PRODUCT_ID)
            self.device.set_nonblocking(1)
            self.connected = True
        except Exception as e:
            self.connected = False
            raise RuntimeError(f"Cannot open device:\n{e}\nTry running as Administrator.")

    def disconnect(self):
        if self.device:
            try:
                self.device.close()
            except Exception:
                pass
        self.device    = None
        self.connected = False

    def send(self, value: float, display_mode: str, colour_mode: str, manual_colour: str):
        if not self.connected or not self.device:
            raise RuntimeError("Device not connected")
        colour = _pick_colour(value, colour_mode, manual_colour)
        colors = build_frame(value, display_mode, colour)
        for pkt in build_packets(colors):
            self.device.write(list(pkt))
            time.sleep(0.01)


# ── Tray icon helper ──────────────────────────────────────────────────────────
def _make_tray_icon(temp: float) -> Image.Image:
    img  = Image.new("RGB", (64, 64), "#1a1a2e")
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 63, 63], fill="#1a1a2e")
    draw.text((8, 18), f"{int(temp)}°", fill="white")
    return img


# ── GUI ───────────────────────────────────────────────────────────────────────
class App(tk.Tk):
    BG    = "#1a1a2e"
    ACC   = "#16213e"
    BTN   = "#0f3460"
    GREEN = "#00c853"
    RED   = "#ff1744"
    FG    = "#e0e0e0"

    def __init__(self):
        super().__init__()
        self.title("Thermalright AX120 Digital")
        self.resizable(False, False)
        self.configure(bg=self.BG)

        self.device      = ThermalrightDevice()
        self._running    = False
        self._thread     = None
        self._tray       = None
        self._cycle_idx  = 0
        self._last_value = 0.0

        # Start background metrics updater
        t = threading.Thread(target=update_metrics, daemon=True)
        t.start()

        self._build_ui()
        self._startup_log()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        P = dict(padx=12, pady=5)

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TCombobox",
                        fieldbackground=self.ACC, background=self.ACC,
                        foreground=self.FG, selectbackground=self.BTN)
        style.configure("TScale", background=self.BG, troughcolor=self.ACC)

        # Header
        hdr = tk.Frame(self, bg=self.BTN)
        hdr.pack(fill="x")
        tk.Label(hdr, text="🌡  Thermalright AX120 Digital",
                 bg=self.BTN, fg="white",
                 font=("Segoe UI", 13, "bold"), pady=10).pack()

        # Device status
        row = tk.Frame(self, bg=self.BG); row.pack(fill="x", **P)
        tk.Label(row, text="Device:", bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 10)).pack(side="left")
        self.lbl_device = tk.Label(row, text="● Not connected",
                                   bg=self.BG, fg=self.RED,
                                   font=("Segoe UI", 10, "bold"))
        self.lbl_device.pack(side="left", padx=6)
        tk.Button(row, text="Disconnect", command=self._disconnect,
                  bg="#333", fg=self.FG, relief="flat",
                  font=("Segoe UI", 9), padx=8).pack(side="right")
        tk.Button(row, text="Connect", command=self._connect,
                  bg=self.BTN, fg="white", relief="flat",
                  font=("Segoe UI", 9), padx=8).pack(side="right", padx=4)

        # Value display
        box = tk.Frame(self, bg=self.ACC); box.pack(fill="x", padx=12, pady=(0, 6))
        self.lbl_value = tk.Label(box, text="--",
                                  bg=self.ACC, fg=self.GREEN,
                                  font=("Segoe UI", 40, "bold"))
        self.lbl_value.pack(pady=(10, 0))
        self.lbl_mode_disp = tk.Label(box, text="CPU Temp",
                                      bg=self.ACC, fg="#777",
                                      font=("Segoe UI", 9))
        self.lbl_mode_disp.pack(pady=(0, 8))

        # Cycle configuration
        row2 = tk.Frame(self, bg=self.BG); row2.pack(fill="x", **P)
        tk.Label(row2, text="Display:", bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 10)).pack(side="left")
        self.display_mode_var = tk.StringVar(value="Cycle all")
        ttk.Combobox(row2, textvariable=self.display_mode_var,
                     values=["Cycle all"] + CYCLE_MODES,
                     state="readonly", width=14).pack(side="left", padx=8)

        # Cycle interval
        self.lbl_cycle = tk.Label(row2, text="every 3s", bg=self.BG, fg="#777",
                                  font=("Segoe UI", 9))
        self.lbl_cycle.pack(side="left")
        self.cycle_secs_var = tk.IntVar(value=3)
        ttk.Scale(row2, from_=1, to=10, variable=self.cycle_secs_var,
                  orient="horizontal", length=80,
                  command=lambda v: self.lbl_cycle.config(
                      text=f"every {int(float(v))}s")).pack(side="left", padx=4)

        # Colour mode
        row3 = tk.Frame(self, bg=self.BG); row3.pack(fill="x", **P)
        tk.Label(row3, text="Colour:", bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 10)).pack(side="left")
        self.colour_mode_var = tk.StringVar(value="gradient")
        for val, txt in (("gradient", "Temp gradient"), ("manual", "Manual")):
            tk.Radiobutton(row3, text=txt, variable=self.colour_mode_var, value=val,
                           bg=self.BG, fg=self.FG, selectcolor=self.BTN,
                           activebackground=self.BG,
                           command=self._on_colour_pick).pack(side="left", padx=6)

        # Colour picker
        row4 = tk.Frame(self, bg=self.BG); row4.pack(fill="x", **P)
        tk.Label(row4, text="Preset:", bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 10)).pack(side="left")
        self.colour_var = tk.StringVar(value="Blue")
        ttk.Combobox(row4, textvariable=self.colour_var,
                     values=list(COLOUR_PRESETS.keys()),
                     state="readonly", width=10).pack(side="left", padx=8)
        self.swatch = tk.Label(row4, text="   ", bg="#0000ff", relief="flat", bd=2)
        self.swatch.pack(side="left")
        self.colour_var.trace_add("write", lambda *_: self._on_colour_pick())
        self._on_colour_pick()

        # Update interval
        row5 = tk.Frame(self, bg=self.BG); row5.pack(fill="x", **P)
        tk.Label(row5, text="Update every:", bg=self.BG, fg=self.FG,
                 font=("Segoe UI", 10)).pack(side="left")
        self.interval_var = tk.IntVar(value=2)
        self.lbl_int = tk.Label(row5, text="2s", bg=self.BG, fg=self.FG,
                                font=("Segoe UI", 10), width=3)
        ttk.Scale(row5, from_=1, to=10, variable=self.interval_var,
                  orient="horizontal", length=100,
                  command=lambda v: self.lbl_int.config(
                      text=f"{int(float(v))}s")).pack(side="left", padx=8)
        self.lbl_int.pack(side="left")

        # Start / Stop / Minimise to tray
        row6 = tk.Frame(self, bg=self.BG); row6.pack(fill="x", padx=12, pady=8)
        self.btn_start = tk.Button(row6, text="▶  Start", command=self._start,
                                   bg=self.GREEN, fg="black", relief="flat",
                                   font=("Segoe UI", 11, "bold"), padx=12, pady=6)
        self.btn_start.pack(side="left", expand=True, fill="x", padx=(0, 4))
        self.btn_stop = tk.Button(row6, text="■  Stop", command=self._stop,
                                  bg=self.RED, fg="white", relief="flat",
                                  font=("Segoe UI", 11, "bold"),
                                  padx=12, pady=6, state="disabled")
        self.btn_stop.pack(side="left", expand=True, fill="x", padx=(0, 4))
        self.btn_tray = tk.Button(row6, text="⬇ Tray", command=self._to_tray,
                                  bg=self.BTN, fg="white", relief="flat",
                                  font=("Segoe UI", 11, "bold"), padx=12, pady=6)
        self.btn_tray.pack(side="left", expand=True, fill="x")

        # Log
        self.log = tk.Text(self, height=7, bg="#0d0d1a", fg="#aaa",
                           font=("Consolas", 8), relief="flat",
                           state="disabled", wrap="word")
        self.log.pack(fill="x", padx=12, pady=(0, 12))

    def _on_colour_pick(self, *_):
        c = COLOUR_PRESETS.get(self.colour_var.get(), "0000ff")
        self.swatch.configure(bg=f"#{c}")

    def _startup_log(self):
        issues = []
        if not HID_AVAILABLE:
            issues.append("• hidapi not installed → pip install hidapi")
        if not TRAY_AVAILABLE:
            issues.append("• pystray/pillow not installed → pip install pystray pillow  (needed for tray icon)")
        if not ctypes.windll.shell32.IsUserAnAdmin():
            issues.append("⚠ Not Administrator — HID write may fail")
        if issues:
            self._log("Startup notes:\n" + "\n".join(issues))
        else:
            self._log("Ready. Click Connect then Start.")

    def _connect(self):
        try:
            self.device.connect()
            self.lbl_device.config(text="● Connected", fg=self.GREEN)
            self._log(f"Connected  VID={VENDOR_ID:#06x}  PID={PRODUCT_ID:#06x}")
        except Exception as e:
            self.lbl_device.config(text="● Error", fg=self.RED)
            self._log(f"ERROR: {e}")
            messagebox.showerror("Connection failed", str(e))

    def _disconnect(self):
        self._stop()
        self.device.disconnect()
        self.lbl_device.config(text="● Not connected", fg=self.RED)
        self._log("Disconnected.")

    def _start(self):
        if not self.device.connected:
            messagebox.showwarning("Not connected", "Please connect to the device first.")
            return
        self._running = True
        self._cycle_idx = 0
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self._log("Controller started.")

    def _stop(self):
        self._running = False
        self.btn_start.config(state="normal")
        self.btn_stop.config(state="disabled")
        self._log("Controller stopped.")

    def _current_display_mode(self) -> str:
        selected = self.display_mode_var.get()
        if selected == "Cycle all":
            return CYCLE_MODES[self._cycle_idx % len(CYCLE_MODES)]
        return selected

    def _loop(self):
        last_cycle_time = time.time()
        while self._running:
            try:
                # Advance cycle if needed
                selected = self.display_mode_var.get()
                if selected == "Cycle all":
                    if time.time() - last_cycle_time >= self.cycle_secs_var.get():
                        self._cycle_idx = (self._cycle_idx + 1) % len(CYCLE_MODES)
                        last_cycle_time = time.time()

                display_mode = self._current_display_mode()
                value = get_metric(display_mode)

                if value is None:
                    # Silently skip this slot (e.g. GPU temp unavailable on integrated)
                    if selected == "Cycle all":
                        self._cycle_idx = (self._cycle_idx + 1) % len(CYCLE_MODES)
                        last_cycle_time = time.time()
                    time.sleep(self.interval_var.get())
                    continue

                colour_mode = self.colour_mode_var.get()
                manual      = COLOUR_PRESETS.get(self.colour_var.get(), "0000ff")
                self.device.send(value, display_mode, colour_mode, manual)

                self._last_value = value
                unit = "°C" if "Temp" in display_mode else "%"
                self.after(0, self.lbl_value.config,
                           {"text": f"{value:.0f}{unit}"})
                self.after(0, self.lbl_mode_disp.config,
                           {"text": display_mode})
                self.after(0, self._log,
                           f"{display_mode}: {value:.1f}{unit}")

                # Update tray icon
                if self._tray and TRAY_AVAILABLE:
                    try:
                        self._tray.icon = _make_tray_icon(value)
                    except Exception:
                        pass

            except Exception as e:
                self.after(0, self._log, f"ERROR: {e}")
                self._running = False
                self.after(0, self.btn_start.config, {"state": "normal"})
                self.after(0, self.btn_stop.config,  {"state": "disabled"})
                break

            time.sleep(self.interval_var.get())

    def _to_tray(self):
        if not TRAY_AVAILABLE:
            messagebox.showinfo("Tray unavailable",
                                "Install pystray and pillow:\npip install pystray pillow")
            return
        self.withdraw()
        img = _make_tray_icon(self._last_value)
        menu = pystray.Menu(
            pystray.MenuItem("Show", self._from_tray, default=True),
            pystray.MenuItem("Quit", self._quit_from_tray),
        )
        self._tray = pystray.Icon("thermalright", img, "Thermalright AX120", menu)
        threading.Thread(target=self._tray.run, daemon=True).start()

    def _from_tray(self):
        if self._tray:
            self._tray.stop()
            self._tray = None
        self.after(0, self.deiconify)

    def _quit_from_tray(self):
        if self._tray:
            self._tray.stop()
            self._tray = None
        self.after(0, self._on_close)

    def _log(self, msg: str):
        self.log.configure(state="normal")
        self.log.insert("end", f"{time.strftime('%H:%M:%S')}  {msg}\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _on_close(self):
        self._stop()
        self.device.disconnect()
        self.destroy()


# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    if sys.platform == "win32" and not ctypes.windll.shell32.IsUserAnAdmin():
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable,
            f'"{os.path.abspath(__file__)}"', None, 1)
        sys.exit(0)

    app = App()
    app.mainloop()
