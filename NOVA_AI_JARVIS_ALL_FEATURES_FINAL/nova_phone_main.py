"""Permission-based Android control center; uses existing NOVA phone bridge."""
import os, re, shutil, subprocess, threading, shlex, json
from pathlib import Path
from PyQt6.QtCore import QObject, pyqtSignal, QDateTime
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QLineEdit,QPlainTextEdit,QComboBox,QFileDialog,QMessageBox,QDateTimeEdit,QToolBar,QInputDialog)
import main
from core import phone_manager as pm
from core.phone_notification_server import read_notifications

class Bus(QObject):
    result=pyqtSignal(str)

class PhoneCenter(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("NOVA / Phone Control Center")
        self.resize(820,720)
        self.setStyleSheet("QDialog{background:#101b25;color:#d7f5fa} QLabel{color:#a9e9e4} QPushButton,QLineEdit,QComboBox,QDateTimeEdit,QPlainTextEdit{background:#172d3b;color:#e0f7ff;border:1px solid #345767;border-radius:6px;padding:7px} QPushButton:hover{background:#245064}")
        self.bus=Bus(self); self.bus.result.connect(self.done)
        self.busy=False
        self.layout=QVBoxLayout(self)
        self.layout.addWidget(QLabel("ANDROID  /  DEVICE CONTROL"))
        self.profile_path=Path(os.getenv("LOCALAPPDATA",str(Path.home()))) / "NOVA" / "phone_profiles.json"
        self.profile_number=QLineEdit(); self.profile_number.setPlaceholderText("Your mobile number (+91...)")
        self.layout.addWidget(self.profile_number)
        self.row([("Pair / save phone",self.pair_profile),("Connect by number",self.connect_profile),("Forget saved phone",self.forget_profile)])
        self.address=QLineEdit(); self.address.setPlaceholderText("Wireless debugging IP:port (optional)")
        self.layout.addWidget(self.address)
        self.row([("Connect",lambda:self.run(lambda:pm.connect(self.address.text().strip()))),("Status",lambda:self.run(pm.status)),("Device info",lambda:self.run(pm.info)),("Storage",lambda:self.shell("df","-h","/sdcard")),("Disconnect",self.disconnect)])
        self.row([("Mirror phone",lambda:self.mirror(False)),("Camera mirror",lambda:self.mirror(True)),("Screenshot",lambda:self.run(pm.screenshot)),("Notifications",lambda:self.run(lambda:read_notifications(30)))])
        self.row([("Volume +",lambda:self.run(lambda:pm.volume("up"))),("Volume -",lambda:self.run(lambda:pm.volume("down"))),("Mute",lambda:self.run(lambda:pm.volume("mute"))),("Lock",lambda:self.shell("input","keyevent","223")),("Find phone",lambda:self.shell("am","start","-a","android.intent.action.VIEW","-d","content://settings/system/ringtone","-t","audio/*"))])
        self.app=QComboBox(); self.app.setEditable(True); self.app.addItems(sorted(pm.APP_PACKAGES)); self.layout.addWidget(self.app)
        self.row([("Open selected app",lambda:self.run(lambda:pm.launch_app(self.app.currentText()))),("Installed apps",lambda:self.shell("pm","list","packages","-3")),("Media play/pause",lambda:self.run(lambda:pm.media("play_pause")))])
        self.number=QLineEdit(); self.number.setPlaceholderText("Recipient / phone number"); self.layout.addWidget(self.number)
        self.message=QLineEdit(); self.message.setPlaceholderText("SMS message"); self.layout.addWidget(self.message)
        self.when=QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600)); self.when.setCalendarPopup(True); self.layout.addWidget(self.when)
        self.row([("Send SMS",lambda:self.sms(False)),("Schedule SMS composer",lambda:self.sms(True)),("Open dialer",self.dial),("Open call history",lambda:self.shell("am","start","-a","android.intent.action.VIEW","-t","vnd.android.cursor.dir/calls")),("Open messages",lambda:self.shell("am","start","-a","android.intent.action.MAIN","-c","android.intent.category.APP_MESSAGING"))])
        self.remote=QLineEdit("/sdcard/Download"); self.layout.addWidget(self.remote)
        self.row([("Browse path",lambda:self.shell("ls","-la",self.remote.text())),("Download path",self.pull),("Upload file",self.push),("Clipboard read",lambda:self.run(pm.clipboard_get)),("Clipboard send",self.clip)])
        self.output=QPlainTextEdit(); self.output.setReadOnly(True); self.layout.addWidget(self.output,1)
        self.layout.addWidget(QLabel("Actions require an authorized Android device. Camera and mirroring use scrcpy."))
    def profiles(self):
        if not self.profile_path.exists(): return {}
        return json.loads(self.profile_path.read_text(encoding="utf-8"))
    def save_profiles(self, profiles):
        self.profile_path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.profile_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(profiles),encoding="utf-8")
        tmp.replace(self.profile_path)
    def profile_key(self):
        n=re.sub(r"[\s()-]","",self.profile_number.text())
        if re.fullmatch(r"[0-9]{10}",n): n="+91"+n
        if not re.fullmatch(r"\+[0-9]{8,15}",n):
            raise ValueError("Enter a mobile number including country code.")
        return n
    def identity(self, serial):
        value=pm._run("-s",serial,"shell","getprop","ro.serialno").strip()
        if not value or value.lower() in ("unknown","null"): raise RuntimeError("Device does not expose a stable serial; cannot save a reliable profile.")
        return value
    def pair_profile(self):
        if self.busy:return
        try: n=self.profile_key()
        except Exception as e:self.output.setPlainText(str(e));return
        endpoint=self.address.text().strip()
        if endpoint and not re.fullmatch(r"[0-9.]+:[0-9]{1,5}",endpoint):
            self.output.setPlainText("Enter the wireless debugging connection IP:port.");return
        if QMessageBox.question(self,"Authorize phone","Save this number as a local label for your own authorized Android device? This does not verify SIM ownership.")!=QMessageBox.StandardButton.Yes:return
        def work():
            if endpoint: pm._run("connect",endpoint)
            serial=self.serial()
            identity=self.identity(serial)
            profiles=self.profiles()
            profiles[n]={"identity":identity,"endpoint":serial}
            self.save_profiles(profiles)
            pm._run("-s",serial,"reverse","tcp:8765","tcp:8765")
            return "Phone profile saved. Android ADB authorization verified. Use Connect by number next time."
        self.run(work)
    def connect_profile(self):
        try:n=self.profile_key()
        except Exception as e:self.output.setPlainText(str(e));return
        def work():
            profile=self.profiles().get(n)
            if not profile: return "No saved profile. Authorize your phone in Android wireless debugging first, then Pair / save phone."
            def match():
                for serial in pm.devices():
                    try:
                        if self.identity(serial)==profile["identity"]:return serial
                    except Exception:pass
                return None
            serial=match()
            if not serial:
                endpoint=profile["endpoint"]
                if ":" in endpoint:
                    try:pm._run("connect",endpoint,timeout=5)
                    except Exception:pass
                serial=match()
            if not serial:
                return "Saved phone unavailable. Enable wireless debugging and reconnect using its current IP:port, then try again."
            if len(pm.devices())!=1:
                return "Disconnect other Android devices before using this profile."
            os.environ["NOVA_PHONE_ADDRESS"]=serial
            pm._run("-s",serial,"reverse","tcp:8765","tcp:8765")
            return "Saved phone connected: "+pm.status()
        self.run(work)
    def forget_profile(self):
        if self.busy:return
        try:n=self.profile_key()
        except Exception as e:self.output.setPlainText(str(e));return
        if QMessageBox.question(self,"Forget phone","Remove this local profile? To revoke ADB access, also forget this computer in Android wireless debugging.")!=QMessageBox.StandardButton.Yes:return
        def work():
            profiles=self.profiles();profiles.pop(n,None);self.save_profiles(profiles)
            return "Local phone profile removed."
        self.run(work)
    def row(self,items):
        row=QHBoxLayout(); self.layout.addLayout(row)
        for name,fn in items:
            b=QPushButton(name); b.clicked.connect(lambda checked=False,f=fn:f()); row.addWidget(b)
    def run(self,fn):
        if self.busy:return
        self.busy=True; self.output.setPlainText("Working...")
        def worker():
            try: result=fn()
            except Exception as e: result="Error: "+str(e)
            self.bus.result.emit(str(result))
        threading.Thread(target=worker,daemon=True).start()
    def done(self,result):
        self.busy=False; self.output.setPlainText(result)
    def serial(self):
        ds=pm.devices()
        if len(ds)!=1: raise RuntimeError("Connect exactly one authorized Android device first.")
        return ds[0]
    def shell(self,*args):
        self.run(lambda:pm._run("-s",self.serial(),"shell",shlex.join(args)))
    def disconnect(self):
        if QMessageBox.question(self,"Disconnect","Disconnect the phone?")==QMessageBox.StandardButton.Yes:
            self.run(pm.disconnect)
    def mirror(self,camera):
        if camera and QMessageBox.question(self,"Camera","Start visible camera mirroring on your authorized phone?")==QMessageBox.StandardButton.No:return
        def work():
            exe=shutil.which("scrcpy")
            if not exe: raise RuntimeError("Install scrcpy and restart NOVA.")
            args=[exe,"-s",self.serial(),"--max-size=1280","--max-fps=30"]
            if camera:args+=["--video-source=camera","--no-audio"]
            subprocess.Popen(args)
            return "scrcpy launched. Check its window for connection or device errors."
        self.run(work)
    def sms(self,schedule):
        n=self.number.text().strip(); m=self.message.text().strip(); t=self.when.dateTime().toMSecsSinceEpoch()
        if not re.fullmatch(r"\+?[0-9]{5,15}",n) or not m:
            self.output.setPlainText("Enter a valid number and message.");return
        if schedule and t<=QDateTime.currentMSecsSinceEpoch():
            self.output.setPlainText("Choose a future time.");return
        if QMessageBox.question(self,"Confirm SMS",f"{'Schedule composer' if schedule else 'Send SMS'} to {n}?\n{m}")!=QMessageBox.StandardButton.Yes:return
        def work():
            self.serial()
            return pm.schedule_sms(n,m,t) if schedule else pm.send_sms(n,m)
        self.run(work)
    def dial(self):
        n=self.number.text().strip()
        if not re.fullmatch(r"\+?[0-9]{5,15}",n):self.output.setPlainText("Enter a valid phone number.");return
        self.shell("am","start","-a","android.intent.action.DIAL","-d","tel:"+n)
    def pull(self):
        remote=self.remote.text().strip()
        dest=QFileDialog.getExistingDirectory(self,"Save phone files to")
        if dest and remote:self.run(lambda:pm._run("-s",self.serial(),"pull",remote,dest,timeout=300))
    def push(self):
        src,_=QFileDialog.getOpenFileName(self,"Select file to upload")
        remote=self.remote.text().strip()
        if src and remote and QMessageBox.question(self,"Upload",f"Upload {Path(src).name} to {remote}? Existing files may be overwritten.")==QMessageBox.StandardButton.Yes:
            self.run(lambda:pm._run("-s",self.serial(),"push",src,remote,timeout=300))
    def clip(self):
        from PyQt6.QtWidgets import QApplication
        value=QApplication.clipboard().text()
        if value and QMessageBox.question(self,"Clipboard","Send current laptop clipboard text to phone?")==QMessageBox.StandardButton.Yes:
            self.run(lambda:pm.clipboard_set(value))

class PhoneNova(main.NovaWindow):
    def __init__(self,orchestrator):
        super().__init__(orchestrator)
        self.phone_center=PhoneCenter(self)
        bar=QToolBar("Phone Connect",self); self.addToolBar(bar)
        b=QPushButton("PHONE CONTROL CENTER"); b.clicked.connect(self.phone_center.show);bar.addWidget(b)
        self.add_message("NOVA","Phone Control Center ready. Open it from the toolbar.")
if __name__=="__main__":
    main.NovaWindow=PhoneNova
    raise SystemExit(main.main())
