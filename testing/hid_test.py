"""
Thermalright AX120 Digital - HID Packet Tester
Run as Administrator.
Tries different packet formats and lets you send raw packets manually.
"""
import sys, os, ctypes, time

print("=" * 60)
print("THERMALRIGHT HID PACKET TESTER")
print("=" * 60)
print(f"Admin: {bool(ctypes.windll.shell32.IsUserAnAdmin())}")
print()

try:
    import hid
except ImportError:
    print("ERROR: pip install hidapi")
    sys.exit(1)

VENDOR_ID  = 0x0416
PRODUCT_ID = 0x8001

# ── Open device ───────────────────────────────────────────────
print("Opening device...")
try:
    dev = hid.device()
    dev.open(VENDOR_ID, PRODUCT_ID)
    dev.set_nonblocking(1)
    print("  OK - device opened")
    # Print device info
    info = hid.enumerate(VENDOR_ID, PRODUCT_ID)
    if info:
        d = info[0]
        print(f"  Manufacturer:  {d.get('manufacturer_string')}")
        print(f"  Product:       {d.get('product_string')}")
        print(f"  Usage page:    {d.get('usage_page'):#06x}")
        print(f"  Usage:         {d.get('usage'):#06x}")
        print(f"  Report size:   {d.get('report_descriptor_size', 'unknown')}")
except Exception as e:
    print(f"  FAILED: {e}")
    print("  Run as Administrator!")
    sys.exit(1)

print()

def send_packet(pkt: list, label: str = ""):
    """Send a 65-byte packet (report ID + 64 bytes) and print result."""
    # Pad or trim to exactly 65 bytes
    pkt = list(pkt)
    while len(pkt) < 65:
        pkt.append(0x00)
    pkt = pkt[:65]
    hex_str = " ".join(f"{b:02x}" for b in pkt[:16]) + " ..."
    print(f"  SEND [{label}]: {hex_str}")
    try:
        written = dev.write(pkt)
        print(f"  SENT: {written} bytes written")
        time.sleep(0.1)
        # Try to read response
        resp = dev.read(64, timeout_ms=200)
        if resp:
            print(f"  RECV: {' '.join(f'{b:02x}' for b in resp[:16])}")
        else:
            print(f"  RECV: (no response)")
    except Exception as e:
        print(f"  ERROR: {e}")
    print()

print("── Testing known packet formats ────────────────────────")
print("Watch your cooler display after each packet...")
print()

TEMP = 42  # test temperature value

# Format 1: Original MathieuxHugo format
# [report_id, 0x10, temp_int, temp_dec, R, G, B, ...]
p1 = [0x00, 0x10, TEMP, 0, 0, 100, 255, 0x00]
send_packet(p1, "MathieuxHugo original")
input("Did display change? (Enter to continue)")

# Format 2: No report ID prepended (some HID devices don't use report IDs)
p2 = [0x10, TEMP, 0, 0, 100, 255, 0x00]
send_packet(p2, "No report ID")
input("Did display change? (Enter to continue)")

# Format 3: Report ID 0x01
p3 = [0x01, 0x10, TEMP, 0, 0, 100, 255, 0x00]
send_packet(p3, "Report ID 0x01")
input("Did display change? (Enter to continue)")

# Format 4: What the Thermalright Windows app likely sends
# Command byte 0x01, then temp as single byte, then RGB
p4 = [0x00, 0x01, TEMP, 0, 100, 255, 0x00]
send_packet(p4, "Command 0x01")
input("Did display change? (Enter to continue)")

# Format 5: temp as two bytes little-endian, no decimal split
p5 = [0x00, 0x10, TEMP & 0xFF, (TEMP >> 8) & 0xFF, 0, 100, 255, 0x00]
send_packet(p5, "Temp as 16-bit LE")
input("Did display change? (Enter to continue)")

# Format 6: Pure colour only, no temp bytes
p6 = [0x00, 0x10, 0, 100, 255, 0x00]
send_packet(p6, "Colour only")
input("Did display change? (Enter to continue)")

# Format 7: Try reading what the official app sends by just reading
print("── Passive read (run official app now if you have it) ──")
print("Reading HID reports for 5 seconds - run official Thermalright app now...")
deadline = time.time() + 5
while time.time() < deadline:
    data = dev.read(64, timeout_ms=100)
    if data:
        print(f"  RECV: {' '.join(f'{b:02x}' for b in data)}")

print()
print("── Manual packet sender ────────────────────────────────")
print("Enter hex bytes space-separated (e.g.: 00 10 2a 00 ff 00 00)")
print("Type 'quit' to exit")
print()
while True:
    raw = input("Packet> ").strip()
    if raw.lower() in ("quit", "exit", "q"):
        break
    if not raw:
        continue
    try:
        pkt = [int(x, 16) for x in raw.split()]
        send_packet(pkt, "manual")
    except ValueError as e:
        print(f"  Bad input: {e}")

dev.close()
print("Done.")
