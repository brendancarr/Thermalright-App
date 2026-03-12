"""
Thermalright AX120 Digital - LED Index Mapper
Lights up one LED at a time so you can see which index = which position.
Run as Administrator.
"""
import sys, os, ctypes, time
import numpy as np

try:
    import hid
except ImportError:
    print("pip install hidapi"); sys.exit(1)

VENDOR_ID  = 0x0416
PRODUCT_ID = 0x8001
NUMBER_OF_LEDS = 84
HEADER = bytes.fromhex('dadbdcdd000000000000000000000000fc0000ff')

def send_frame(dev, colors):
    """Send full 84-LED colour frame to device."""
    message = "".join(colors)
    header_hex = HEADER.hex()
    chunk0 = message[:86]
    p0 = bytes.fromhex("00" + header_hex + chunk0.ljust(86, '0'))
    dev.write(list(p0))
    time.sleep(0.01)
    rest = message[86:]
    for i in range(4):
        chunk = rest[i*128:(i+1)*128].ljust(128, '0')
        dev.write(list(bytes.fromhex("00" + chunk)))
        time.sleep(0.01)

def light_single(dev, index, colour="ffffff"):
    """Light up a single LED, all others off."""
    colors = ["000000"] * NUMBER_OF_LEDS
    colors[index] = colour
    send_frame(dev, colors)

def light_range(dev, indices, colour="ffffff"):
    """Light up a list of LEDs, all others off."""
    colors = ["000000"] * NUMBER_OF_LEDS
    for i in indices:
        colors[i] = colour
    send_frame(dev, colors)

def all_off(dev):
    send_frame(dev, ["000000"] * NUMBER_OF_LEDS)

print("=" * 60)
print("THERMALRIGHT AX120 - LED MAPPER")
print("=" * 60)
print(f"Admin: {bool(ctypes.windll.shell32.IsUserAnAdmin())}")
print()

dev = hid.device()
try:
    dev.open(VENDOR_ID, PRODUCT_ID)
    dev.set_nonblocking(1)
    print("Device opened OK")
except Exception as e:
    print(f"Failed: {e}"); sys.exit(1)

print()
print("Commands:")
print("  <number>        Light up single LED (e.g. '5')")
print("  <n>-<m>         Light up range (e.g. '0-10')")
print("  scan            Step through all LEDs one by one (press Enter each time)")
print("  scan <n> <m>    Step through range n to m")
print("  all             Light all LEDs white")
print("  off             All LEDs off")
print("  quit            Exit")
print()

while True:
    raw = input("LED> ").strip().lower()
    if not raw:
        continue
    if raw in ("quit", "q", "exit"):
        break
    elif raw == "off":
        all_off(dev)
        print("  All off")
    elif raw == "all":
        send_frame(dev, ["ffffff"] * NUMBER_OF_LEDS)
        print("  All on (white)")
    elif raw == "scan":
        print("  Scanning all 84 LEDs. Press Enter to advance, 'q' to stop.")
        for i in range(NUMBER_OF_LEDS):
            light_single(dev, i, "00ff00")
            r = input(f"  LED {i:2d} is lit (green). Enter=next, q=stop: ").strip()
            if r.lower() == 'q':
                break
        all_off(dev)
    elif raw.startswith("scan "):
        parts = raw.split()
        try:
            start, end = int(parts[1]), int(parts[2])
            print(f"  Scanning LEDs {start} to {end}. Enter=next, q=stop.")
            for i in range(start, end+1):
                light_single(dev, i, "00ff00")
                r = input(f"  LED {i:2d} lit. Enter=next, q=stop: ").strip()
                if r.lower() == 'q':
                    break
            all_off(dev)
        except Exception as e:
            print(f"  Usage: scan <start> <end>  — {e}")
    elif "-" in raw and not raw.startswith("-"):
        try:
            a, b = raw.split("-")
            indices = list(range(int(a), int(b)+1))
            light_range(dev, indices)
            print(f"  LEDs {a}-{b} lit")
        except Exception as e:
            print(f"  Error: {e}")
    else:
        try:
            i = int(raw)
            light_single(dev, i, "00ff00")
            print(f"  LED {i} lit (green)")
        except Exception as e:
            print(f"  Unknown command: {e}")

all_off(dev)
dev.close()
print("Done.")
