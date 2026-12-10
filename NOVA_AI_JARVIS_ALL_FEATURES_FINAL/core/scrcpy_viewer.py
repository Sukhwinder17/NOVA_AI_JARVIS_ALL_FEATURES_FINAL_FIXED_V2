"""Launch upstream scrcpy using an explicitly selected, authorized ADB device.
Firebase pairing is independent. No debugging settings or trust are changed here.
"""
from __future__ import annotations
import os
import shutil
import ipaddress
import re
from pathlib import Path
from PyQt6.QtCore import QProcess, QProcessEnvironment, Qt, QSettings, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
    QPlainTextEdit, QLineEdit, QMessageBox, QFormLayout,
)

ROOT = Path(__file__).resolve().parent.parent


def find_scrcpy():
    local = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    configured = os.environ.get("NOVA_SCRCPY", "").strip()
    candidates = [Path(configured)] if configured else []
    if shutil.which("scrcpy"):
        candidates.append(Path(shutil.which("scrcpy")))
    candidates += [ROOT / "tools" / "scrcpy" / "scrcpy.exe",
                   local / "Microsoft" / "WinGet" / "Links" / "scrcpy.exe",
                   Path.home() / "Downloads" / "scrcpy-win64-v2.5" / "scrcpy-win64-v2.5" / "scrcpy.exe",
                   Path.home() / "Downloads" / "scrcpy-win64-v2.5" / "scrcpy.exe"]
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


def private_endpoint(value):
    host, sep, port = value.strip().rpartition(":")
    if not sep or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("Enter the displayed IP:port.")
    try:
        addr = ipaddress.IPv4Address(host)
    except ValueError:
        raise ValueError("Enter an IPv4 address and port.")
    networks = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
    if not any(addr in ipaddress.ip_network(net) for net in networks):
        raise ValueError("Use a trusted local network or private tailnet endpoint only.")
    return f"{addr}:{int(port)}"


class ScrcpyDialog(QDialog):
    mode_changed = pyqtSignal(str)
    internet_requested = pyqtSignal(str)
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("NOVA | Phone Remote")
        self.resize(700, 650)
        layout = QVBoxLayout(self)
        title = QLabel("Live Android display — authorized scrcpy connection")
        layout.addWidget(title)
        desc = QLabel("Use an Android device you own and have authorized for USB or wireless debugging. "
                      "NOVA hotspot pairing does not authorize ADB. On wireless, use a trusted network.")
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
        self.settings = QSettings("NOVA", "FastMirror")
        self.auto_launch = False
        self.hybrid = False
        self.stopping = False
        self.stage = "devices"
        self.pending_code = ""
        self.pending_connect = ""
        self.attempted_saved = False
        self.probe_timeout = QTimer(self)
        self.probe_timeout.setSingleShot(True)
        self.probe_timeout.timeout.connect(self.abort_probe)
        form = QFormLayout()
        self.pair_address = QLineEdit()
        self.pair_address.setPlaceholderText("Phone pairing dialog IP:port")
        self.pair_code = QLineEdit()
        self.pair_code.setPlaceholderText("Six-digit Android code")
        self.pair_code.setEchoMode(QLineEdit.EchoMode.Password)
        self.connect_address = QLineEdit()
        self.connect_address.setPlaceholderText("Wireless debugging main screen IP:port")
        self.connect_address.setText(str(self.settings.value("endpoint", "")))
        form.addRow("Pairing address", self.pair_address)
        form.addRow("Pairing code", self.pair_code)
        form.addRow("Connection address", self.connect_address)
        layout.addLayout(form)
        setup_row = QHBoxLayout()
        self.pair_button = QPushButton("Pair & connect once")
        self.pair_button.clicked.connect(self.pair_wireless)
        self.connect_button = QPushButton("Connect & control phone")
        self.connect_button.clicked.connect(self.one_click)
        setup_row.addWidget(self.pair_button);setup_row.addWidget(self.connect_button)
        layout.addLayout(setup_row)
        self.mode_label = QLabel("Connection mode: Not connected")
        layout.addWidget(self.mode_label)
        self.mode_changed.connect(lambda mode: self.mode_label.setText("Connection mode: " + mode))
        guide = QLabel("Offline: use an authorized USB cable, trusted Wi-Fi, or a laptop hotspot. "
                       "No internet is needed for scrcpy. For a hotspot, turn it on in Windows and join it on Android first. "
                       "Airplane mode works over USB, or Wi-Fi if you turn it back on. "
                       "The connection must be explicitly authorized by Android.")
        guide.setWordWrap(True);layout.addWidget(guide)
        display_help = QLabel("In the separate live display window, use the mouse for normal touch interaction. "
                              "Right-click when the phone display is off to wake it. "
                              "Protected Android screens may remain hidden; unlock on the phone if required. "
                              "This mode does not change or bypass Android authentication.")
        display_help.setWordWrap(True);layout.addWidget(display_help)
        self.quality = QComboBox()
        self.quality.addItem("Balanced • up to 60 FPS / 4 Mbps", ("1280", "60", "4M"))
        self.quality.addItem("Slow network • up to 30 FPS / 2 Mbps", ("800", "30", "2M"))
        self.quality.addItem("High quality • up to 60 FPS / 8 Mbps", ("1920", "60", "8M"))
        self.quality.setCurrentIndex(2)
        layout.addWidget(self.quality)
        self.audio = QComboBox()
        self.audio.addItem("Audio on laptop (if supported)", True)
        self.audio.addItem("Audio on phone", False)
        self.audio.setCurrentIndex(0 if str(self.settings.value("audio_on_laptop", "true")).lower()=="true" else 1)
        self.audio.currentIndexChanged.connect(lambda _index:self.settings.setValue("audio_on_laptop", "true" if self.audio.currentData() else "false"))
        layout.addWidget(self.audio)
        audio_hint=QLabel("Choose audio before starting the viewer. Stop and restart mirroring to change it. Android may restrict audio capture.")
        audio_hint.setWordWrap(True);layout.addWidget(audio_hint)
        helptext = QLabel("Install once: winget install --exact Genymobile.scrcpy\n"
                          "Wireless: enable Wireless debugging on Android, pair with your computer, "
                          "then connect using the phone's displayed IP and port. "
                          "Do not expose ADB to the public internet.")
        helptext.setWordWrap(True); layout.addWidget(helptext)
        self.log = QPlainTextEdit(); self.log.setReadOnly(True); self.log.document().setMaximumBlockCount(120)
        layout.addWidget(self.log)
        self.probe = QProcess(self)
        self.probe.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.probe.finished.connect(self.probe_done)
        self.probe.started.connect(self.probe_started)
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
        self.pair_button.setEnabled(not running and not probing)
        self.connect_button.setEnabled(not running and not probing)
        self.audio.setEnabled(not running and not probing)
        self.quality.setEnabled(not running and not probing)

    def fallback(self, reason):
        self.auto_launch = False
        self.mode_changed.emit("Local unavailable")
        self.state.setText(reason)
        self.sync_buttons()
        if self.hybrid and not self.stopping:
            self.hybrid = False
            self.internet_requested.emit(reason)

    def start_hybrid(self):
        self.hybrid = True
        self.stopping = False
        self.one_click()

    def prepare_tools(self):
        self.scrcpy = find_scrcpy()
        self.adb = find_adb(self.scrcpy)
        if not self.scrcpy or not self.adb:
            self.state.setText("Install scrcpy once: winget install --exact Genymobile.scrcpy")
            self.sync_buttons()
            return False
        return True

    def run_probe(self, stage, args):
        self.stage = stage
        self.probe.start(self.adb, args)
        self.probe_timeout.start(8000 if stage in ("devices", "connect") and self.hybrid else 20000)
        self.sync_buttons()

    def probe_started(self):
        if self.stage == "pair":
            self.probe.write((self.pending_code + "\n").encode("ascii"))
            self.probe.closeWriteChannel()
            self.pending_code = ""

    def abort_probe(self):
        self.pending_code = ""
        self.auto_launch = False
        self.stage = "aborted"
        self.probe.kill()
        self.fallback("Local connection timed out. Check wireless debugging and the displayed ports.")

    def pair_wireless(self):
        if self.probe.state() != QProcess.ProcessState.NotRunning or self.player.state() != QProcess.ProcessState.NotRunning:
            return
        try:
            pairing = private_endpoint(self.pair_address.text())
            endpoint = private_endpoint(self.connect_address.text())
            code = self.pair_code.text().strip()
            if not re.fullmatch(r"[0-9]{6}", code):
                raise ValueError("Enter the six-digit code displayed on your phone.")
            if pairing == endpoint:
                raise ValueError("Pairing port and connection port are different. Check both Android screens.")
        except ValueError as exc:
            self.state.setText(str(exc));return
        if not self.prepare_tools():return
        self.hybrid = False
        self.pending_code = code
        self.pair_code.clear()
        self.pending_connect = endpoint
        self.auto_launch = True
        self.attempted_saved = True
        self.state.setText("Pairing with your phone...")
        self.run_probe("pair", ["pair", pairing])

    def one_click(self):
        if self.probe.state() != QProcess.ProcessState.NotRunning or self.player.state() != QProcess.ProcessState.NotRunning:
            return
        if not self.prepare_tools():
            self.fallback("Local mirroring tools not available. Install scrcpy to enable offline mirroring.");return
        self.auto_launch = True
        self.mode_changed.emit("Checking local devices")
        self.attempted_saved = False
        self.state.setText("Looking for your remembered authorized phone...")
        self.run_probe("devices", ["devices", "-l"])

    def probe_done(self, exit_code, exit_status):
        self.probe_timeout.stop()
        stage = self.stage
        if stage == "devices":
            self.devices_done(exit_code, exit_status)
            return
        result = bytes(self.probe.readAllStandardOutput()).decode("utf-8", "replace")
        if stage == "pair":
            self.pending_code = ""
            if exit_code == 0 and "successfully paired" in result.lower():
                self.state.setText("Paired. Connecting to the phone's debugging endpoint...")
                self.run_probe("connect", ["connect", self.pending_connect])
                return
            self.auto_launch = False
            self.state.setText("Pairing failed. Open a fresh pairing code on Android and check the pairing port.")
        elif stage == "connect":
            if exit_code == 0 and ("connected to" in result.lower() or "already connected" in result.lower()) and "failed" not in result.lower():
                self.settings.setValue("endpoint", self.pending_connect)
                self.settings.setValue("serial", self.pending_connect)
                self.run_probe("devices", ["devices", "-l"])
                return
            self.fallback("Could not reach the remembered phone on the local network.")
            return
        self.sync_buttons()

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
        self.hybrid = False
        self.auto_launch = False
        self.run_probe("devices", ["devices", "-l"])

    def probe_error(self, _):
        self.probe_timeout.stop();self.pending_code = "";self.auto_launch = False
        self.fallback("Could not run ADB: " + self.probe.errorString())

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
        saved = str(self.settings.value("serial", ""))
        index = self.devices.findData(saved) if saved else -1
        if index >= 0:self.devices.setCurrentIndex(index)
        if self.auto_launch:
            if index >= 0:
                self.auto_launch = False;self.start_mirror();return
            if not self.attempted_saved:
                try: endpoint = private_endpoint(self.connect_address.text())
                except ValueError: endpoint = ""
                if endpoint:
                    self.attempted_saved = True;self.pending_connect = endpoint
                    self.run_probe("connect", ["connect", endpoint]);return
            self.auto_launch = False
            if not self.devices.count():
                self.fallback("No reachable authorized USB or wireless ADB device.");return
        self.state.setText("Select your authorized phone, then Start fast mirror." if self.devices.count()
                           else "No authorized device. Connect USB or use Android Wireless debugging; accept the phone's authorization prompt.")
        self.sync_buttons()

    def start_mirror(self):
        if self.player.state() != QProcess.ProcessState.NotRunning:
            return
        serial = self.devices.currentData()
        if not serial or not self.scrcpy or not self.adb:
            return
        self.stopping = False
        self.settings.setValue("serial", str(serial))
        try:
            self.settings.setValue("endpoint", private_endpoint(str(serial)))
            self.mode_changed.emit("Direct IP / local Wi-Fi or private VPN")
        except ValueError:
            self.mode_changed.emit("Wireless ADB" if "._adb-tls-connect._tcp" in str(serial) else "USB / authorized ADB")
        size, fps, bitrate = self.quality.currentData()
        env = QProcessEnvironment.systemEnvironment()
        env.insert("ADB", self.adb)
        self.player.setProcessEnvironment(env)
        self.player.setWorkingDirectory(str(self.scrcpy.parent))
        self.log.clear()
        args=["--serial", str(serial), "--max-size", size, "--max-fps", fps,
              "--video-bit-rate", bitrate, "--window-title", "NOVA | Live Android Screen"]
        if not self.audio.currentData():args.append("--no-audio")
        self.player.start(str(self.scrcpy), args)
        self.sync_buttons()

    def player_log(self):
        value = bytes(self.player.readAllStandardOutput()).decode("utf-8", "replace").strip()
        if value:
            self.log.appendPlainText(value)
            if "Texture:" in value or "Renderer:" in value:
                self.state.setText("Live display running in a separate scrcpy window. Android protected screens may be unavailable.")

    def player_done(self, code, _):
        self.player_log()
        self.state.setText("Mirror closed." if code == 0 else f"Mirror exited ({code}). Check output and ADB connection.")
        self.mode_changed.emit("Disconnected")
        self.sync_buttons()
        if code != 0 and self.hybrid and not self.stopping:self.fallback("Local mirror stopped unexpectedly.")

    def player_error(self, _):
        self.fallback("Could not launch scrcpy: " + self.player.errorString())

    def stop_mirror(self):
        self.stopping = True;self.hybrid = False
        if self.player.state() != QProcess.ProcessState.NotRunning:
            self.player.terminate()

    def closeEvent(self, event):
        self.stop_mirror()
        self.auto_launch = False;self.pending_code = ""
        if self.probe.state() != QProcess.ProcessState.NotRunning:
            self.stage = "aborted";self.probe_timeout.stop();self.probe.kill()
        super().closeEvent(event)
