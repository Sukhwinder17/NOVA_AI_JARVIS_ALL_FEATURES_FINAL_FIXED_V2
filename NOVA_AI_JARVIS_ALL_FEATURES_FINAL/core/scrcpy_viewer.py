"""Launch upstream scrcpy using an explicitly selected, authorized ADB device.
Firebase pairing is independent. No debugging settings or trust are changed here.
"""
from __future__ import annotations
import os
import shutil
from pathlib import Path
from PyQt6.QtCore import QProcess, QProcessEnvironment, Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QPlainTextEdit, QLineEdit, QMessageBox,
)

ROOT = Path(__file__).resolve().parent.parent


def find_scrcpy():
    local = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    configured = os.environ.get("NOVA_SCRCPY", "").strip()
    candidates = [Path(configured)] if configured else []
    if shutil.which("scrcpy"):
        candidates.append(Path(shutil.which("scrcpy")))
    candidates += [ROOT / "tools" / "scrcpy" / "scrcpy.exe",
                   local / "Microsoft" / "WinGet" / "Links" / "scrcpy.exe"]
    packages = local / "Microsoft" / "WinGet" / "Packages"
    if packages.is_dir():
        for folder in packages.glob("Genymobile.scrcpy*"):
            candidates.extend(folder.glob("*/scrcpy.exe"))
            candidates.append(folder / "scrcpy.exe")
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def find_adb(scrcpy):
    if scrcpy and (scrcpy.parent / "adb.exe").is_file():
        return str(scrcpy.parent / "adb.exe")
    configured = os.environ.get("NOVA_ADB", "").strip()
    return (shutil.which(configured) if configured else None) or shutil.which("adb")


class ScrcpyDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("NOVA | Fast Android Mirror")
        self.resize(620, 460)
        layout = QVBoxLayout(self)
        title = QLabel("High-speed screen mirroring — scrcpy")
        layout.addWidget(title)
        desc = QLabel("Use an Android device you own and have authorized for USB or wireless debugging. "
                      "Firebase pairing does not authorize ADB. On wireless, use a trusted network.")
        desc.setWordWrap(True); layout.addWidget(desc)
        self.state = QLabel("Checking scrcpy and connected devices...")
        self.state.setWordWrap(True); layout.addWidget(self.state)
        self.devices = QComboBox(); layout.addWidget(self.devices)
        row = QHBoxLayout()
        self.refresh_button = QPushButton("Refresh devices"); self.refresh_button.clicked.connect(self.refresh_devices)
        self.start_button = QPushButton("Start fast mirror"); self.start_button.clicked.connect(self.start_mirror)
        self.stop_button = QPushButton("Stop mirror"); self.stop_button.clicked.connect(self.stop_mirror)
        for button in (self.refresh_button, self.start_button, self.stop_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.quality = QComboBox()
        self.quality.addItem("Balanced • up to 60 FPS / 4 Mbps", ("1280", "60", "4M"))
        self.quality.addItem("Slow network • up to 30 FPS / 2 Mbps", ("800", "30", "2M"))
        self.quality.addItem("High quality • up to 60 FPS / 8 Mbps", ("1920", "60", "8M"))
        layout.addWidget(self.quality)
        helptext = QLabel("Install once: winget install --exact Genymobile.scrcpy\n"
                          "Wireless: enable Wireless debugging on Android, pair with your computer, "
                          "then connect using the phone's displayed IP and port. "
                          "Do not expose ADB to the public internet.")
        helptext.setWordWrap(True); layout.addWidget(helptext)
        self.log = QPlainTextEdit(); self.log.setReadOnly(True); self.log.document().setMaximumBlockCount(120)
        layout.addWidget(self.log)
        self.probe = QProcess(self)
        self.probe.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.probe.finished.connect(self.devices_done)
        self.probe.errorOccurred.connect(self.probe_error)
        self.player = QProcess(self)
        self.player.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.player.readyReadStandardOutput.connect(self.player_log)
        self.player.started.connect(lambda: self.state.setText("scrcpy launched; waiting for Android video."))
        self.player.finished.connect(self.player_done)
        self.player.errorOccurred.connect(self.player_error)
        self.scrcpy = None
        self.adb = None
        self.sync_buttons()

    def sync_buttons(self):
        probing = self.probe.state() != QProcess.ProcessState.NotRunning
        running = self.player.state() != QProcess.ProcessState.NotRunning
        self.refresh_button.setEnabled(not probing and not running)
        self.start_button.setEnabled(not probing and not running and self.devices.count() > 0 and bool(self.scrcpy))
        self.stop_button.setEnabled(running)
        self.devices.setEnabled(not running and not probing)

    def refresh_devices(self):
        if self.probe.state() != QProcess.ProcessState.NotRunning or self.player.state() != QProcess.ProcessState.NotRunning:
            return
        self.devices.clear()
        self.scrcpy = find_scrcpy()
        self.adb = find_adb(self.scrcpy)
        if not self.scrcpy or not self.adb:
            self.state.setText("scrcpy or ADB not found. Install using the command above, then restart NOVA.")
            self.sync_buttons(); return
        self.state.setText("Checking authorized ADB devices...")
        self.probe.start(self.adb, ["devices", "-l"])
        self.sync_buttons()

    def probe_error(self, _):
        self.state.setText("Could not run ADB: " + self.probe.errorString())
        self.sync_buttons()

    def devices_done(self, exit_code, _):
        result = bytes(self.probe.readAllStandardOutput()).decode("utf-8", "replace")
        self.log.setPlainText(result.strip())
        self.devices.clear()
        if exit_code == 0:
            for line in result.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[1] == "device" and parts[0] != "List":
                    serial = parts[0]
                    model = next((part[6:] for part in parts[2:] if part.startswith("model:")), "Android")
                    self.devices.addItem(f"{model} — {serial}", serial)
        self.state.setText("Select your authorized phone, then Start fast mirror." if self.devices.count()
                           else "No authorized device. Connect USB or use Android Wireless debugging; accept the phone's authorization prompt.")
        self.sync_buttons()

    def start_mirror(self):
        if self.player.state() != QProcess.ProcessState.NotRunning:
            return
        serial = self.devices.currentData()
        if not serial or not self.scrcpy or not self.adb:
            return
        size, fps, bitrate = self.quality.currentData()
        env = QProcessEnvironment.systemEnvironment()
        env.insert("ADB", self.adb)
        self.player.setProcessEnvironment(env)
        self.player.setWorkingDirectory(str(self.scrcpy.parent))
        self.log.clear()
        self.player.start(str(self.scrcpy), ["--serial", str(serial), "--max-size", size,
                          "--max-fps", fps, "--video-bit-rate", bitrate, "--no-audio",
                          "--window-title", "NOVA | Live Android Screen"])
        self.sync_buttons()

    def player_log(self):
        value = bytes(self.player.readAllStandardOutput()).decode("utf-8", "replace").strip()
        if value:
            self.log.appendPlainText(value)
            if "Texture:" in value or "Renderer:" in value:
                self.state.setText("Screen viewer running. Use the scrcpy window to control your phone.")

    def player_done(self, code, _):
        self.player_log()
        self.state.setText("Mirror closed." if code == 0 else f"Mirror exited ({code}). Check output and ADB connection.")
        self.sync_buttons()

    def player_error(self, _):
        self.state.setText("Could not launch scrcpy: " + self.player.errorString())
        self.sync_buttons()

    def stop_mirror(self):
        if self.player.state() != QProcess.ProcessState.NotRunning:
            self.player.terminate()

    def closeEvent(self, event):
        self.stop_mirror()
        super().closeEvent(event)
