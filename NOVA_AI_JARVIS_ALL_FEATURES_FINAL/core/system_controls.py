"""Local Windows system controls; no cloud provider required."""
import re
import os
import subprocess
from pathlib import Path
from datetime import datetime

def execute(action, value=None):
    try:
        import psutil
        if action.startswith("volume") or action in ("mute", "unmute"):
            import comtypes
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
            from ctypes import cast, POINTER
            comtypes.CoInitialize()
            try:
                device = AudioUtilities.GetSpeakers()
                endpoint = getattr(device, "EndpointVolume", None)
                if endpoint is None:
                    endpoint = cast(device.Activate(IAudioEndpointVolume._iid_, 23, None), POINTER(IAudioEndpointVolume))
                if action in ("mute", "unmute"):
                    endpoint.SetMute(int(action == "mute"), None)
                    return "Audio muted." if endpoint.GetMute() else "Audio unmuted."
                current = round(endpoint.GetMasterVolumeLevelScalar()*100)
                target = value if action == "volume_set" else current + (10 if action == "volume_up" else -10)
                endpoint.SetMasterVolumeLevelScalar(max(0,min(100,target))/100, None)
                return f"Volume: {round(endpoint.GetMasterVolumeLevelScalar()*100)}%."
            finally:
                comtypes.CoUninitialize()
        if action.startswith("brightness"):
            import screen_brightness_control as sbc
            current = sbc.get_brightness(display=0)[0]
            target = value if action == "brightness_set" else current + (10 if action == "brightness_up" else -10)
            sbc.set_brightness(max(0,min(100,target)), display=0)
            return f"Brightness: {sbc.get_brightness(display=0)[0]}%."
        if action == "stats":
            import platform
            battery = psutil.sensors_battery()
            return f"{platform.system()} {platform.release()} | CPU: {psutil.cpu_percent(interval=0.3)}% | RAM: {psutil.virtual_memory().percent}% | Battery: {str(battery.percent)+'%' if battery else 'Unavailable'}"
        if action == "disk":
            return "\n".join(f"{p.mountpoint}: {psutil.disk_usage(p.mountpoint).free/1024**3:.1f} GB free" for p in psutil.disk_partitions() if os.path.exists(p.mountpoint) and "cdrom" not in p.opts)
        if action == "apps":
            return "Running processes:\n" + ", ".join(sorted({p.info["name"] for p in psutil.process_iter(["name"]) if p.info["name"]}))
        if action == "clipboard":
            import pyperclip
            return "Clipboard (local): " + str(pyperclip.paste())[:4000]
        if action == "screenshot":
            import pyautogui
            folder = Path.home() / "Pictures" / "NOVA Screenshots"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".png")
            pyautogui.screenshot().save(path)
            return f"Screenshot saved: {path}"
        if action == "minimize":
            import pyautogui
            pyautogui.hotkey("win", "m")
            return "Minimize-all shortcut sent."
        if action == "taskmanager":
            subprocess.Popen(["taskmgr.exe"])
            return "Task Manager launched."
        if action == "settings":
            os.startfile("ms-settings:")
            return "Windows Settings launched."
        return "Unsupported system control."
    except Exception as exc:
        return f"System control failed ({action}): {exc}"

def dispatch(text):
    t = text.strip().casefold().rstrip(".?!")
    t = re.sub(r"^please\s+", "", t)
    m = re.fullmatch(r"(?:set|increase|decrease|change|adjust)\s+(?:my\s+)?(?:screen\s+)?(volume|brightness)\s+to\s+(\d{1,3})\s*%?", t)
    if m:
        n = int(m[2])
        return execute(m[1]+"_set", n) if n <= 100 else "Enter a percentage from 0 to 100."
    m = re.fullmatch(r"(increase|decrease|raise|lower)\s+(?:my\s+)?(?:screen\s+)?(volume|brightness)", t)
    if m:
        return execute(m[2]+("_up" if m[1] in ("increase","raise") else "_down"))
    aliases = {"mute":"mute","mute my computer":"mute","unmute":"unmute","unmute my computer":"unmute","take a screenshot":"screenshot","minimize all windows":"minimize","show my clipboard":"clipboard","show running applications":"apps","show available disk space":"disk","show my cpu and ram usage":"stats","show my battery percentage":"stats","show my system information":"stats","open task manager":"taskmanager","open windows settings":"settings"}
    return execute(aliases[t]) if t in aliases else None
