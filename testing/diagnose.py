"""
Thermalright LCD - Diagnostics v4 - run as Administrator
"""
import sys, os, ctypes, datetime

print("=" * 60)
print("THERMALRIGHT LCD DIAGNOSTICS v4")
print("=" * 60)
print(f"Admin: {bool(ctypes.windll.shell32.IsUserAnAdmin())}")
print()

dll_dir  = os.path.dirname(os.path.abspath(__file__))
dll_path = os.path.join(dll_dir, "LibreHardwareMonitorLib.dll")

stat = os.stat(dll_path)
print(f"LHM DLL: {stat.st_size/1024:.0f} KB, modified {datetime.datetime.fromtimestamp(stat.st_mtime)}")
print()

from pythonnet import load
load("coreclr")
import clr
if dll_dir not in sys.path:
    sys.path.insert(0, dll_dir)
clr.AddReference("LibreHardwareMonitorLib")
from LibreHardwareMonitor.Hardware import Computer, HardwareType, SensorType

computer = Computer()
computer.IsCpuEnabled         = True
computer.IsGpuEnabled         = True
computer.IsMotherboardEnabled = True
computer.Open()

print("-- ALL hardware and sensors ------------------------------------")
for hw in computer.Hardware:
    print(f"\n  [{hw.HardwareType}] {hw.Name}")
    hw.Update()
    for s in hw.Sensors:
        val = f"{s.Value}" if s.Value is not None else "None"
        print(f"      {str(s.SensorType):20s} | {s.Name:35s} = {val}")
    for sub in hw.SubHardware:
        sub.Update()
        print(f"    (sub) [{sub.HardwareType}] {sub.Name}")
        for s in sub.Sensors:
            val = f"{s.Value}" if s.Value is not None else "None"
            print(f"          {str(s.SensorType):20s} | {s.Name:35s} = {val}")

computer.Close()
print()
print("=" * 60)
input("Press Enter to exit...")
