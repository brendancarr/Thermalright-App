"""
Fetch remaining source files needed for AX120 Digital LED layout.
"""
import urllib.request, os

out_dir = os.path.dirname(os.path.abspath(__file__))

files = {
    "src_mathieux_device_configurations.py": "https://raw.githubusercontent.com/MathieuxHugo/digital_thermal_right_lcd/main/src/device_configurations.py",
    "src_mathieux_displayer.py":             "https://raw.githubusercontent.com/MathieuxHugo/digital_thermal_right_lcd/main/src/displayer.py",
    "src_mathieux_metrics.py":               "https://raw.githubusercontent.com/MathieuxHugo/digital_thermal_right_lcd/main/src/metrics.py",
    "src_mathieux_utils.py":                 "https://raw.githubusercontent.com/MathieuxHugo/digital_thermal_right_lcd/main/src/utils.py",
    "src_ushan_config.py":                   "https://raw.githubusercontent.com/Ushan-destiny/Thermalright-LCD-Windows/main/src/config.py",
    "src_ushan_metrics.py":                  "https://raw.githubusercontent.com/Ushan-destiny/Thermalright-LCD-Windows/main/src/metrics.py",
    "src_ushan_utils.py":                    "https://raw.githubusercontent.com/Ushan-destiny/Thermalright-LCD-Windows/main/src/utils.py",
    "src_ushan_config_json":                 "https://raw.githubusercontent.com/Ushan-destiny/Thermalright-LCD-Windows/main/src/config.json",
}

for filename, url in files.items():
    path = os.path.join(out_dir, filename)
    print(f"Fetching {filename} ...")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            content = resp.read()
        with open(path, "wb") as f:
            f.write(content)
        print(f"  Saved {len(content)} bytes")
    except Exception as e:
        print(f"  FAILED: {e}")

print("\nDone.")
