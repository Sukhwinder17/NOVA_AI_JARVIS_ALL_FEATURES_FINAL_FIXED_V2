"""Remote status pilot. No ADB or browser needed after native pairing."""
import os, json, time, re, threading, uuid, base64
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError
import win32crypt
from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot, QTimer, Qt, QProcess, QProcessEnvironment, QSettings
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QInputDialog, QComboBox, QHBoxLayout, QFileDialog, QSizePolicy
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QLineEdit, QPushButton, QToolBar, QMessageBox, QPlainTextEdit
import main
from core.scrcpy_viewer import ScrcpyDialog, find_scrcpy, find_adb, private_endpoint
from core.local_mirror import LocalDialog, PROFILE as LOCAL_PAIRING_PROFILE

HOST="https://nova-phone-connect.web.app/__/firebase/init.json"
DB="https://nova-phone-connect-default-rtdb.asia-southeast1.firebasedatabase.app"
PROFILE=Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"NOVA"/"remote_link.dpapi"
def http(url, method="GET", payload=None, form=False):
    body=None if payload is None else (urlencode(payload) if form else json.dumps(payload)).encode()
    req=Request(url, data=body,method=method,headers={"Content-Type":"application/x-www-form-urlencoded" if form else "application/json"})
    try:
        with urlopen(req,timeout=15) as r:
            raw=r.read(262145)
            if len(raw)>262144:raise RuntimeError("Response too large")
            return json.loads(raw)
    except HTTPError as e:
        try:
            detail=json.loads(e.read(8192)).get("error","")
            if isinstance(detail,dict):detail=detail.get("message","")
            detail=str(detail)[:180]
        except Exception:detail=""
        raise RuntimeError(f"Firebase HTTP {e.code}: {detail or 'Request rejected'}. Check authentication, invitation expiry and deployed rules.") from None

class Bridge:
    def __init__(self):
        self.profile={}
        if PROFILE.exists():
            self.profile=json.loads(win32crypt.CryptUnprotectData(PROFILE.read_bytes(),None,None,None,0)[1])
        self.token="";self.expiry=0;self.key=""
    def save(self):
        PROFILE.parent.mkdir(parents=True,exist_ok=True)
        raw=json.dumps(self.profile).encode()
        temp=PROFILE.with_suffix(".tmp")
        temp.write_bytes(win32crypt.CryptProtectData(raw,"NOVA remote link",None,None,None,0))
        temp.replace(PROFILE)
    def auth(self):
        if self.token and time.monotonic()<self.expiry:return
        if not self.key:
            print('[Remote Phone] Loading Firebase configuration',flush=True)
            c=http(HOST)
            if c.get("projectId")!="nova-phone-connect":raise RuntimeError("Unexpected Firebase project")
            self.key=c["apiKey"]
        if self.profile.get("refresh"):
            print("[Remote Phone] Refreshing laptop authentication",flush=True)
            j=http("https://securetoken.googleapis.com/v1/token?"+urlencode({"key":self.key}),"POST",{"grant_type":"refresh_token","refresh_token":self.profile["refresh"]},True)
            self.profile.update(refresh=j["refresh_token"],uid=j["user_id"]);self.token=j["id_token"]
        else:
            print("[Remote Phone] Creating laptop authentication",flush=True)
            j=http("https://identitytoolkit.googleapis.com/v1/accounts:signUp?"+urlencode({"key":self.key}),"POST",{"returnSecureToken":True})
            self.profile.update(refresh=j["refreshToken"],uid=j["localId"]);self.token=j["idToken"]
        self.expiry=time.monotonic()+3000;self.save()
    def db(self,code,suffix="",method="GET",payload=None):
        if not re.fullmatch(r"[a-f0-9]{32}",code):raise RuntimeError("Enter the full invitation")
        self.auth()
        return http(DB+"/novaPairV1/"+code+suffix+".json?"+urlencode({"auth":self.token}),method,payload)
    def pair(self,code):
        self.auth()
        try:
            print("[Remote Phone] Submitting pairing request",flush=True)
            self.db(code,"/peer","PUT",self.profile["uid"])
        except RuntimeError as original:
            # A previous request might have been accepted before local saving.
            try:
                existing=self.db(code)
                if not existing or existing.get("peer")!=self.profile["uid"]:raise original
            except Exception:
                raise original from None
        print("[Remote Phone] Firebase accepted pairing request",flush=True)
        self.profile["code"]=code;self.save()
        return "Connection requested.\nLaptop identity: "+self.profile["uid"]+"\nCompare this on the phone and approve, then start sharing."
    def status(self):
        if not self.profile.get("code"):
            return "No saved pairing. Create an invitation on the native Android app."
        d=self.db(self.profile["code"])
        if not d or d.get("peer")!=self.profile["uid"]:raise RuntimeError("Pairing unavailable. Revoke and pair again if needed.")
        if not d.get("approved"):
            return "Waiting for phone approval.\nLaptop identity: "+self.profile["uid"]
        s=d.get("status") or {}
        age=time.time()-s.get("seen",0)/1000
        if not s or age>95 or age< -60:
            return "PAIRED / OFFLINE\nOpen the companion and start sharing. Check both device clocks."
        return f"PAIRED / ONLINE (recent heartbeat)\nModel: {s.get('model','Unknown')}\nBattery: {s.get('battery','Unknown')}%\nLast update: {max(0,int(age))} seconds ago\nScreen: {'ACTIVE' if s.get('screen') else 'Not active'}\nControls: {'ENABLED' if s.get('controls') else 'Off'}\nCapture: {s.get('capture','Waiting for frame')}"
    def command(self,action,args):
        code=self.profile.get("code","")
        if not code:raise RuntimeError("Pair your phone first.")
        d=self.db(code)
        if not d or d.get("peer")!=self.profile["uid"] or not d.get("approved"):raise RuntimeError("Pairing not approved.")
        if time.time()-(d.get("status") or {}).get("seen",0)/1000>95:raise RuntimeError("Phone offline.")
        old=d.get("request")
        if old and old.get("expires",0)>time.time()*1000:raise RuntimeError("Previous command still pending; wait for its expiry.")
        if d.get("response") is not None:self.db(code,"/response","DELETE")
        if old is not None:self.db(code,"/request","DELETE")
        rid=uuid.uuid4().hex
        self.db(code,"/request","PUT",{"id":rid,"action":action,"args":json.dumps(args,ensure_ascii=False),"expires":int(time.time()*1000)+60000})
        deadline=time.monotonic()+(12 if action=="frame" else 45)
        try:
            while time.monotonic()<deadline:
                result=self.db(code,"/response")
                if result and result.get("id")==rid:
                    if not result.get("ok"):raise RuntimeError(result.get("value","Phone rejected command"))
                    return result["value"]
                time.sleep(0.5 if action=="frame" else 1)
            raise RuntimeError("No screen frame response; check phone sharing and Firebase rules." if action=="frame" else "No execution confirmation. Do not automatically retry SMS.")
        finally:
            try:
                self.db(code,"/response","DELETE");self.db(code,"/request","DELETE")
            except Exception:pass
    def forget(self):
        self.profile.pop("code",None);self.save()
        return "Local pairing forgotten. Revoke it on the phone to remove remote access."

class PhoneScreen(QLabel):
    gesture=pyqtSignal(dict)
    def point(self,event):
        p=self.pixmap()
        if p is None or p.isNull():return None
        x=(event.position().x()-(self.width()-p.width())/2)/p.width()
        y=(event.position().y()-(self.height()-p.height())/2)/p.height()
        return (x,y) if 0<=x<=1 and 0<=y<=1 else None
    def mousePressEvent(self,event):
        self.origin=self.point(event) if event.button()==Qt.MouseButton.LeftButton else None
    def mouseReleaseEvent(self,event):
        start=getattr(self,"origin",None);end=self.point(event)
        self.origin=None
        if start is None or end is None:return
        args={"x":start[0],"y":start[1]}
        if abs(end[0]-start[0])+abs(end[1]-start[1])>0.035:
            args.update(x2=end[0],y2=end[1])
        self.gesture.emit(args)

class Bus(QObject):
    result=pyqtSignal(str)
class RemoteDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("NOVA / Remote Phone");self.resize(1050,690)
        outer=QHBoxLayout(self);layout=QVBoxLayout();viewer=QVBoxLayout();outer.addLayout(layout,1);outer.addLayout(viewer,2);layout.addWidget(QLabel("Remote phone connection"))
        self.code=QLineEdit();self.code.setPlaceholderText("32-character invitation from Android app");layout.addWidget(self.code)
        self.output=QPlainTextEdit();self.output.setReadOnly(True);self.output.setMaximumHeight(200);layout.addWidget(self.output)
        self.output.setStyleSheet("QPlainTextEdit { background-color: #08131c; color: #e7fdff; border: 1px solid #155066; padding: 8px; font-size: 13px; selection-background-color: #155066; selection-color: white; }")
        self.output.setPlainText("Ready. Create a fresh invitation on your phone, paste it above, then request connection.")
        self.state_label=QLabel("Ready");self.state_label.setWordWrap(True);self.state_label.setStyleSheet("color: #aaf5ff; font-size: 13px;");layout.addWidget(self.state_label)
        self.bridge=None;self.busy=False;self.bus=Bus(self);self.bus.result.connect(self.on_worker_result, Qt.ConnectionType.QueuedConnection)
        self.buttons=[];self.operation="";self.auto_enabled=True
        for label,fn in [("Request connection",self.pair),("Reconnect / refresh status",self.refresh),("Forget local pairing",self.forget)]:
            b=QPushButton(label);b.setAutoDefault(False);b.setDefault(False);b.clicked.connect(fn);layout.addWidget(b);self.buttons.append(b)
        self.actions=QComboBox()
        self.actions.addItems(["ring","info","network","contacts","notifications","sms","schedule","schedules","cancel","frame","tap","swipe","back","home","recents","type"])
        layout.addWidget(self.actions)
        cmd=QPushButton("Run remote feature");cmd.clicked.connect(self.remote_command);layout.addWidget(cmd);self.buttons.append(cmd)
        self.screen=PhoneScreen("Phone screen — approve capture on Android first");self.screen.gesture.connect(lambda a:self.send_command("swipe" if "x2" in a else "tap",a));self.screen.setAlignment(Qt.AlignmentFlag.AlignCenter);viewer.addWidget(self.screen,1)
        self.screen.setMinimumSize(240,240);self.screen.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)
        self.frame_image=None
        start_screen=QPushButton("Start Screen Mirroring");start_screen.clicked.connect(self.request_screen);viewer.addWidget(start_screen);self.buttons.append(start_screen)
        fast=QPushButton("Fast Mirror (authorized ADB)");fast.clicked.connect(parent.open_fast_mirror);viewer.addWidget(fast)
        row=QHBoxLayout()
        for name,fn in [("Refresh screen",lambda:self.send_command("frame",{})),("Save screenshot",self.save_screen),("Live preview",self.toggle_preview),("Full screen",self.toggle_fullscreen)]:
            b=QPushButton(name);b.clicked.connect(fn);row.addWidget(b);self.buttons.append(b)
        viewer.addLayout(row)
        layout.addStretch(1)
        self.preview=False;self.auto_screen=True;self.next_preview=0;self.approval_until=0;self.next_status=0;self.frame_received_at=0
        self.preview_timer=QTimer(self);self.preview_timer.timeout.connect(self.preview_tick);self.preview_timer.start(1000)
        self.code.returnPressed.connect(self.pair)
        self.timer=QTimer(self);self.timer.setTimerType(Qt.TimerType.CoarseTimer);self.timer.timeout.connect(self.auto_refresh);self.timer.start(3000)
        QTimer.singleShot(0,self.auto_refresh)
    def request_screen(self):
        if self.busy:return
        self.auto_screen=True;self.preview=False;self.next_preview=0;self.approval_until=0
        self.run(lambda b:b.command("request_screen",{}),"screen_request")
    def toggle_fullscreen(self):
        if self.isFullScreen():self.showNormal()
        else:self.showFullScreen()
    def showEvent(self,event):
        super().showEvent(event)
        if self.auto_screen:
            self.next_status=0
            QTimer.singleShot(0,self.auto_refresh)
    def hideEvent(self,event):
        self.approval_until=0;self.preview=False;self.frame_image=None;self.screen.clear();self.screen.setText("Phone screen — approve capture on Android first")
        super().hideEvent(event)
    def toggle_preview(self):
        self.preview=not self.preview;self.auto_screen=self.preview;self.next_preview=0
        self.state_label.setText("Live preview enabled (slow frames)" if self.preview else "Live preview stopped")
        if self.preview:self.preview_tick()
    def preview_tick(self):
        if not self.isVisible():return
        now=time.monotonic()
        if self.frame_image is not None and now-self.frame_received_at>12:
            self.frame_image=None;self.screen.clear();self.screen.setText("Waiting for a fresh phone screen...")
        if self.busy:return
        if self.auto_screen and now>=self.next_status:
            self.auto_refresh()
            if self.busy:return
        if self.preview and now>=self.next_preview:self.send_command("frame",{})
    def save_screen(self):
        if self.frame_image is None:return
        path,_=QFileDialog.getSaveFileName(self,"Save phone screenshot","","PNG image (*.png)")
        if path:self.frame_image.save(path,"PNG")
    def send_command(self,action,args):
        if self.busy:return
        if action in ("tap","swipe") and (self.frame_image is None or time.monotonic()-self.frame_received_at>12):
            self.state_label.setText("Wait for a fresh screen frame before controlling.");return
        self.run(lambda b:b.command(action,args),"frame" if action=="frame" else "command")
    def remote_command(self):
        action=self.actions.currentText();args={}
        def ask(label):
            value,ok=QInputDialog.getText(self,"Remote phone",label)
            if not ok:raise ValueError("Cancelled")
            return value
        try:
            if action=="contacts":args["query"]=ask("Contact name")
            if action in ("sms","schedule"):
                args["number"]=ask("Recipient phone number");args["message"]=ask("Exact SMS text")
                if action=="schedule":
                    from datetime import datetime
                    args["when"]=int(datetime.strptime(ask("Local time YYYY-MM-DD HH:MM"),"%Y-%m-%d %H:%M").timestamp()*1000)
                    if args["when"]<=time.time()*1000:raise ValueError("Choose a future time")
                if QMessageBox.question(self,"Confirm SMS",f"{args['number']}\\n{args['message']}\\nConfirm this {action}?")!=QMessageBox.StandardButton.Yes:return
            if action=="cancel":args["id"]=ask("Schedule ID")
            if action=="type":args["text"]=ask("Text to replace in the focused field")
            if action in ("tap","swipe"):
                values=[float(x) for x in ask("Normalized screen coordinates 0–1: x,y"+(",x2,y2" if action=="swipe" else "")).split(",")]
                keys=["x","y","x2","y2"] if action=="swipe" else ["x","y"]
                if len(values)!=len(keys) or not all(0<=x<=1 for x in values):raise ValueError("Invalid coordinates")
                args=dict(zip(keys,values))
            self.send_command(action,args)
        except ValueError as e:self.state_label.setText(str(e))
    def run(self,fn,operation="refresh"):
        if self.busy:return
        self.busy=True;self.operation=operation
        for b in self.buttons:b.setEnabled(False)
        self.state_label.setText("Connecting to Firebase..." if operation=="pair" else "Checking saved pairing..." if operation=="refresh" else "Requesting screen mirroring..." if operation=="screen_request" else "Running phone command..." if operation in ("command","frame") else "Forgetting local pairing...")
        if operation=="pair":
            self.output.setPlainText("Sending connection request to Firebase...")
            print("[Remote Phone] Sending connection request",flush=True)
        def work():
            try:
                if self.bridge is None:self.bridge=Bridge()
                answer=fn(self.bridge)
            except Exception as e:answer="Error: "+str(e)
            self.bus.result.emit(answer)
        threading.Thread(target=work,daemon=True).start()
    @pyqtSlot(str)
    def on_worker_result(self,s):
        self.busy=False
        if self.operation=="frame" and not s.startswith("Error:") and not self.isVisible():s="Error: viewer closed"
        if self.operation=="frame" and not s.startswith("Error:"):
            pix=QPixmap()
            try:
                if pix.loadFromData(base64.b64decode(s,validate=True)):
                    self.frame_image=pix;self.frame_received_at=time.monotonic();self.screen.setPixmap(pix.scaled(self.screen.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation));s="Screen frame received"
                else:s="Error: invalid screen image"
            except Exception:s="Error: invalid screen image"
        if self.operation=="frame":self.next_preview=time.monotonic()+1.5
        if self.operation=="frame" and s.startswith("Error:"):
            self.next_preview=time.monotonic()+3;self.next_status=time.monotonic()+5;self.screen.clear();self.screen.setText(s);self.frame_image=None
        if self.operation=="screen_request":
            if s=="SCREEN_ACTIVE":
                self.preview=self.isVisible();s="Screen session already active. Connecting viewer."
            elif s=="APPROVAL_PENDING":
                self.approval_until=time.monotonic()+120
                self.screen.setText("Tap the NOVA screen approval notification on your phone.")
                s="Approval request sent to your phone. Viewer will connect once approved."
        if self.operation=="refresh":
            online=s.startswith("PAIRED / ONLINE")
            active=online and "Screen: ACTIVE" in s
            self.next_status=time.monotonic()+(15 if active or not self.isVisible() else 2)
            if self.isVisible() and self.auto_screen and active:
                if not self.preview:self.next_preview=0
                self.preview=True;self.approval_until=0
            if not online:
                self.preview=False;self.frame_image=None;self.screen.clear()
                self.screen.setText("Waiting for phone connection and approval...")
        if self.operation=="refresh" and "Screen: Not active" in s:
            self.preview=False;self.frame_image=None;self.screen.clear()
            self.screen.setText("Waiting for phone approval..." if time.monotonic()<self.approval_until else "Click Start Screen Mirroring to request approval.")
        if self.operation!="frame" or s.startswith("Error:"):self.output.setPlainText(s)
        self.state_label.setText("Request failed - see details above." if s.startswith("Error:") else s.splitlines()[0])
        if self.operation in ("refresh","pair","forget"):print("[Remote Phone] "+s.splitlines()[0],flush=True)
        if self.operation in ("refresh","pair","forget") and self.parent() is not None and hasattr(self.parent(),"remote_button"):
            label="REMOTE PHONE · ONLINE" if s.startswith("PAIRED / ONLINE") else "REMOTE PHONE · OFFLINE" if s.startswith("PAIRED / OFFLINE") else "REMOTE PHONE · CHECK" if s.startswith("Error:") else "REMOTE PHONE"
            self.parent().remote_button.setText(label)
        for b in self.buttons:b.setEnabled(True)
        was_pair=self.operation=="pair"
        was_refresh=self.operation=="refresh"
        was_screen_request=self.operation=="screen_request"
        if was_pair:
            self.auto_enabled=not s.startswith("Error:")
            if self.auto_enabled:
                self.code.clear();self.auto_screen=True;self.next_status=0
                self.screen.setText("Waiting for pairing and screen approval on phone...")
        if self.operation=="forget" and not s.startswith("Error:"):
            self.preview=False;self.frame_image=None;self.screen.clear();self.screen.setText("Pair your phone to view its screen.")
        self.operation=""
        if was_pair and self.auto_enabled:QTimer.singleShot(0,self.auto_refresh)
        elif (was_refresh or was_screen_request) and self.preview and self.isVisible():QTimer.singleShot(0,self.preview_tick)
    def pair(self):
        code=self.code.text().strip().lower()
        if not re.fullmatch(r"[a-f0-9]{32}",code):
            self.output.setPlainText("Enter the full 32-character invitation. Create a new one if expired.")
            self.state_label.setText("Invalid invitation format")
            return
        if self.busy:return
        self.auto_enabled=False
        self.run(lambda b:b.pair(code),"pair")
    def auto_refresh(self):
        if self.busy or not self.auto_enabled or self.code.text().strip() or time.monotonic()<self.next_status:return
        if self.bridge is None:
            if PROFILE.exists():self.refresh()
        elif self.bridge.profile.get("code"):
            self.refresh()
    def refresh(self):
        self.auto_enabled=True;self.next_status=time.monotonic()+3
        self.run(lambda b:b.status())
    def forget(self):
        if QMessageBox.question(self,"Forget","Forget saved pairing on this laptop? Also revoke it on the phone.")==QMessageBox.StandardButton.Yes:
            self.run(lambda b:b.forget(),"forget")

class RemoteNova(main.NovaWindow):
    MAX_PHONE_RETRIES=5
    def __init__(self,orchestrator):
        super().__init__(orchestrator)
        self.phone_remote=QProcess(self)
        self.phone_remote.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.phone_remote.readyReadStandardOutput.connect(self.phone_remote_output)
        self.phone_remote.finished.connect(self.phone_remote_finished)
        self.phone_remote.errorOccurred.connect(self.phone_remote_error)
        self.phone_remote.started.connect(self.phone_remote_started)
        self.phone_probe=QProcess(self)
        self.phone_probe.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.phone_probe.finished.connect(self.phone_probe_done)
        self.phone_probe.errorOccurred.connect(self.phone_probe_error)
        self.phone_retry=QTimer(self);self.phone_retry.setSingleShot(True)
        self.phone_retry.timeout.connect(self.check_phone_devices)
        self.phone_stable=QTimer(self);self.phone_stable.setSingleShot(True)
        self.phone_stable.timeout.connect(self.reset_phone_retries)
        self.phone_probe_timeout=QTimer(self);self.phone_probe_timeout.setSingleShot(True)
        self.phone_probe_timeout.timeout.connect(self.abort_phone_probe)
        self.phone_output=""
        self.phone_requested=False;self.phone_serial="";self.phone_attempt=0
        self.phone_stage="";self.phone_scrcpy=None;self.phone_adb=None
        self.phone_hint.hide()
        from PyQt6.QtWidgets import QGridLayout
        bar=self.phone_controls
        self.phone_button_grid=QGridLayout()
        self.phone_button_grid.setSpacing(8)
        self.phone_button=QPushButton("CONNECT PHONE")
        self.phone_button.clicked.connect(self.open_phone_remote);bar.addWidget(self.phone_button)
        self.audio_settings=QSettings("NOVA","PhoneRemote")
        self.audio_on_laptop=self.audio_settings.value("audio_on_laptop",True,type=bool)
        self.audio_switch_pending=False
        self.privacy_enabled=False
        self.restore_display_pending=False
        self.audio_restart_timer=QTimer(self);self.audio_restart_timer.setSingleShot(True)
        self.audio_restart_timer.timeout.connect(self.finish_audio_stop)
        self.audio_button=QPushButton();bar.addWidget(self.audio_button)
        self.audio_button.clicked.connect(self.toggle_phone_audio)
        self.update_audio_button()
        self.privacy_button=QPushButton("PRIVACY: OFF");bar.addWidget(self.privacy_button)
        self.privacy_button.clicked.connect(self.toggle_phone_privacy)
        self.phone_key_process=QProcess(self)
        self.phone_key_process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.phone_key_process.finished.connect(self.phone_key_finished)
        self.phone_key_process.errorOccurred.connect(self.phone_key_error)
        self.phone_key_timer=QTimer(self);self.phone_key_timer.setSingleShot(True)
        self.phone_key_timer.timeout.connect(self.abort_phone_key)
        self.phone_key_buttons=[]
        for i,(label,key,tip) in enumerate([
            ("VOL -",25,"Decrease Android volume"),("VOL +",24,"Increase Android volume"),
            ("MUTE",164,"Toggle phone speaker mute"),
            ("BRIGHT -",220,"Decrease phone display brightness"),
            ("BRIGHT +",221,"Increase phone display brightness"),
            ("SCREEN OFF",223,"Put phone to sleep; Android lock settings apply"),
            ("SCREEN ON",224,"Wake phone display; authentication remains required"),
            ("RECENTS",187,"Open recent Android applications"),
            ("HOME",3,"Return to Android home screen"),
            ("BACK",4,"Go back in Android")]):
            button=QPushButton(label);button.setToolTip(tip)
            button.clicked.connect(lambda checked=False,k=key:self.send_phone_key(k))
            self.phone_button_grid.addWidget(button,i//3,i%3);self.phone_key_buttons.append(button)
        bar.addLayout(self.phone_button_grid)
        self.update_phone_keys()
        from core.region_vision import RegionVision
        self.region_vision=RegionVision(self)
        self.region_controls.addWidget(self.region_vision.make_toolbar_button())
        region_button=QPushButton("Select screen region")
        region_button.clicked.connect(self.region_vision.begin)
        self.region_controls.addWidget(region_button)
        self.email_dashboard = None
        self.inbox_hint.hide()
        self.inbox_content = self.page_layouts["inbox"]
        self.inbox_content.takeAt(self.inbox_content.count()-1)
        self.inbox_load = QPushButton("Open email intelligence")
        self.inbox_load.clicked.connect(self.open_email_dashboard)
        self.inbox_content.addWidget(self.inbox_load)
        self.inbox_content.addStretch()
        self.inbox_opened = False
        from PyQt6.QtWidgets import QApplication
        QApplication.instance().aboutToQuit.connect(self.stop_phone_remote)

    def select_workspace(self,key):
        super().select_workspace(key)
        if key=="inbox" and hasattr(self,"inbox_opened") and not self.inbox_opened:
            self.open_email_dashboard()

    def open_email_dashboard(self):
        try:
            super().select_workspace("inbox")
            if self.email_dashboard is None:
                from core.email_dashboard import EmailDashboard
                self.email_dashboard = EmailDashboard(self.pages["inbox"])
                self.email_dashboard.setWindowFlags(Qt.WindowType.Widget)
                self.email_dashboard.setMinimumSize(0,0)
                self.inbox_content.takeAt(self.inbox_content.count()-1)
                self.inbox_content.addWidget(self.email_dashboard,1)
                self.inbox_load.hide()
            self.inbox_opened=True
            self.email_dashboard.open_dashboard()
        except Exception as exc:
            self.inbox_opened=False
            QMessageBox.warning(self,"Email Intelligence",str(exc))

    def send(self):
        if self.input.text().strip().lower().rstrip(".!") in ("open email dashboard", "open email intelligence", "show email dashboard", "open gmail dashboard"):
            self.input.clear()
            self.open_email_dashboard()
            return
        return super().send()

    def closeEvent(self,event):
        if self.email_dashboard is not None:
            self.email_dashboard.shutdown()
        self.region_vision.shutdown()
        super().closeEvent(event)
    def update_phone_keys(self):
        available=(self.phone_requested and bool(self.phone_serial) and not self.audio_switch_pending
                   and self.phone_remote.state()==QProcess.ProcessState.Running
                   and self.phone_key_process.state()==QProcess.ProcessState.NotRunning)
        for button in self.phone_key_buttons:button.setEnabled(available)
        self.privacy_button.setEnabled(available)
        self.privacy_button.setText("PRIVACY: ON" if self.privacy_enabled else "PRIVACY: OFF")
        self.privacy_button.setToolTip("Turn physical display off/on during this session. Does not disable local input or authentication.")
    def toggle_phone_privacy(self):
        if not self.phone_requested or not self.phone_serial or self.audio_switch_pending:return
        if self.phone_remote.state()!=QProcess.ProcessState.Running:return
        if not self.privacy_enabled:
            answer=QMessageBox.question(self,"Display privacy","Turn off the physical phone display while keeping mirroring active? Local power controls and Android authentication remain available. You can restore the display using the phone power button or scrcpy Alt+Shift+O.")
            if answer!=QMessageBox.StandardButton.Yes:return
        self.restore_display_pending=self.privacy_enabled
        self.privacy_enabled=not self.privacy_enabled
        self.audio_switch_pending=True
        self.phone_stable.stop();self.phone_retry.stop()
        self.audio_restart_timer.start(2500)
        self.update_audio_button();self.update_phone_keys()
        self.phone_remote.terminate()
    def send_phone_key(self,key):
        if key not in (3,4,24,25,164,187,220,221,223,224):return
        if not self.phone_requested or not self.phone_serial or not self.phone_adb:return
        if self.audio_switch_pending or self.phone_remote.state()!=QProcess.ProcessState.Running:return
        if self.phone_key_process.state()!=QProcess.ProcessState.NotRunning:return
        if key==224 and self.privacy_enabled:
            self.toggle_phone_privacy();return
        self.phone_key_process.setProcessEnvironment(self.phone_remote.processEnvironment())
        self.phone_key_process.setWorkingDirectory(str(self.phone_scrcpy.parent))
        self.phone_key_process.start(self.phone_adb,["-s",self.phone_serial,"shell","input","keyevent",str(key)])
        self.phone_key_timer.start(4000);self.update_phone_keys()
    def phone_key_finished(self,code,status):
        self.phone_key_timer.stop()
        output=bytes(self.phone_key_process.readAllStandardOutput()).decode("utf-8","replace")
        self.update_phone_keys()
        if self.phone_requested and (code!=0 or status!=QProcess.ExitStatus.NormalExit):
            self.statusBar().showMessage("Phone button failed. Check the authorized connection. "+output.strip()[:160],6000)
    def phone_key_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.phone_key_timer.stop();self.update_phone_keys()
            if self.phone_requested:self.statusBar().showMessage("Could not send phone button command.",5000)
    def abort_phone_key(self):
        if self.phone_key_process.state()!=QProcess.ProcessState.NotRunning:self.phone_key_process.kill()
    def update_audio_button(self):
        self.audio_button.setText("AUDIO: LAPTOP" if self.audio_on_laptop else "AUDIO: PHONE")
        self.audio_button.setToolTip("Click to switch audio output. Active mirroring briefly restarts.")
        self.audio_button.setEnabled(not self.audio_switch_pending)
    def toggle_phone_audio(self):
        if self.audio_switch_pending:return
        self.audio_on_laptop=not self.audio_on_laptop
        self.audio_settings.setValue("audio_on_laptop",self.audio_on_laptop)
        if self.phone_requested and self.phone_remote.state()!=QProcess.ProcessState.NotRunning:
            self.audio_switch_pending=True
            self.phone_stable.stop();self.phone_retry.stop()
            self.audio_restart_timer.start(2500)
            self.phone_remote.terminate()
        self.update_audio_button();self.update_phone_keys()
    def finish_audio_stop(self):
        if self.phone_remote.state()!=QProcess.ProcessState.NotRunning:self.phone_remote.kill()
    def open_phone_remote(self):
        if self.phone_requested:
            self.stop_phone_remote();return
        if self.phone_remote.state()!=QProcess.ProcessState.NotRunning or self.phone_probe.state()!=QProcess.ProcessState.NotRunning:return
        preferred=Path.home()/"Downloads"/"scrcpy-win64-v2.5"/"scrcpy-win64-v2.5"/"scrcpy.exe"
        self.phone_scrcpy=preferred if preferred.is_file() else find_scrcpy()
        if not self.phone_scrcpy:
            QMessageBox.warning(self,"NOVA Phone Remote","scrcpy not found. Install it or set NOVA_SCRCPY to your scrcpy.exe path.");return
        self.phone_adb=find_adb(self.phone_scrcpy)
        if not self.phone_adb:
            QMessageBox.warning(self,"NOVA Phone Remote","ADB not found. Check your scrcpy installation.");return
        env=QProcessEnvironment.systemEnvironment()
        env.insert("ADB",self.phone_adb)
        for process in (self.phone_remote,self.phone_probe):
            process.setProcessEnvironment(env)
            process.setWorkingDirectory(str(self.phone_scrcpy.parent))
        self.phone_requested=True;self.phone_attempt=0;self.phone_serial=""
        self.privacy_enabled=False;self.restore_display_pending=False;self.update_phone_keys()
        self.phone_button.setText("STOP PHONE")
        self.phone_button.setToolTip("Connecting to your authorized phone. Click to stop.")
        self.check_phone_devices()
    def start_phone_probe(self,stage,args):
        if not self.phone_requested:return
        self.phone_stage=stage
        self.phone_probe.start(self.phone_adb,args)
        self.phone_probe_timeout.start(8000)
    def check_phone_devices(self):
        if not self.phone_requested:return
        if self.phone_remote.state()!=QProcess.ProcessState.NotRunning or self.phone_probe.state()!=QProcess.ProcessState.NotRunning:return
        self.phone_button.setToolTip("Checking authorized Android devices. Click to stop.")
        self.start_phone_probe("devices",["devices"])
    def phone_probe_done(self,code,status):
        self.phone_probe_timeout.stop()
        output=bytes(self.phone_probe.readAllStandardOutput()).decode("utf-8","replace")
        if not self.phone_requested:return
        if self.phone_stage=="connect":
            self.start_phone_probe("verify",["devices"]);return
        if self.phone_stage=="restore_display":
            if code!=0 or status!=QProcess.ExitStatus.NormalExit:
                self.statusBar().showMessage("Display restoration failed. Use the phone power button or Alt+Shift+O in scrcpy.",10000)
            else:
                self.statusBar().showMessage("Display wake requested. Use the normal Android lock screen if required.",8000)
            self.start_phone_probe("verify",["devices"]);return
        if code!=0 or status!=QProcess.ExitStatus.NormalExit:
            self.schedule_phone_retry("ADB could not list authorized devices.");return
        devices=[line.split()[0] for line in output.splitlines() if len(line.split())>=2 and line.split()[1]=="device"]
        if not self.phone_serial:
            if len(devices)!=1:
                self.end_phone_session()
                QMessageBox.warning(self,"NOVA Phone Remote","Connect exactly one previously authorized Android device, then click CONNECT PHONE.");return
            self.phone_serial=devices[0]
        if self.phone_serial in devices:
            if self.restore_display_pending and not self.privacy_enabled:
                # The old scrcpy session has exited. Cycle ordinary display sleep/wake
                # on the same authorized device; Android authentication is unchanged.
                self.restore_display_pending=False
                self.phone_button.setToolTip("Restoring the physical phone display.")
                self.start_phone_probe("restore_display",["-s",self.phone_serial,"shell","input keyevent 223; sleep 1; input keyevent 224"])
                return
            self.phone_output=""
            args=["--serial",self.phone_serial,"-b","8M"]
            if not self.audio_on_laptop:args.append("--no-audio")
            if self.privacy_enabled:args.append("--turn-screen-off")
            self.phone_remote.start(str(self.phone_scrcpy),args)
            return
        if self.phone_stage=="devices":
            try: endpoint=private_endpoint(self.phone_serial)
            except ValueError: endpoint=""
            if endpoint:
                # Reconnect only to the same previously authorized device, not arbitrary hosts.
                self.start_phone_probe("connect",["connect",endpoint]);return
        self.schedule_phone_retry("Previously authorized phone is not reachable.")
    def phone_probe_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.phone_probe_timeout.stop()
            self.schedule_phone_retry("Could not start ADB.")
    def abort_phone_probe(self):
        if self.phone_probe.state()!=QProcess.ProcessState.NotRunning:self.phone_probe.kill()
    def phone_remote_started(self):
        if not self.phone_requested or self.audio_switch_pending:
            self.phone_remote.terminate();return
        self.phone_button.setText("STOP PHONE")
        self.phone_button.setToolTip("Viewer running. Click to stop mirroring and reconnection.")
        self.phone_stable.start(30000);self.update_phone_keys()
    def reset_phone_retries(self):
        if self.phone_requested and self.phone_remote.state()==QProcess.ProcessState.Running:self.phone_attempt=0
    def phone_remote_output(self):
        chunk=bytes(self.phone_remote.readAllStandardOutput()).decode("utf-8","replace")
        self.phone_output=(self.phone_output+chunk)[-4000:]
    def phone_remote_finished(self,code,status):
        self.phone_stable.stop();self.update_phone_keys()
        self.phone_remote_output()
        if self.audio_switch_pending:
            self.audio_restart_timer.stop();self.audio_switch_pending=False;self.update_audio_button()
            if self.phone_requested:
                self.phone_button.setToolTip("Applying viewer settings; reopening the authorized phone viewer.")
                self.phone_retry.start(1000)
            return
        self.privacy_enabled=False;self.restore_display_pending=False;self.update_phone_keys()
        if not self.phone_requested:return
        text=self.phone_output.lower()
        dropped=any(x in text for x in ("device disconnected","device offline","connection lost","connection reset","broken pipe","server disconnected","demuxer error"))
        if code==0 and status==QProcess.ExitStatus.NormalExit and not dropped:
            self.end_phone_session();return
        self.schedule_phone_retry("Phone viewer disconnected.")
    def phone_remote_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.privacy_enabled=False;self.restore_display_pending=False
            self.phone_stable.stop()
            if self.audio_switch_pending:
                self.audio_restart_timer.stop();self.audio_switch_pending=False;self.update_audio_button()
            self.update_phone_keys()
            self.schedule_phone_retry("Could not launch scrcpy.")
    def schedule_phone_retry(self,reason):
        if not self.phone_requested or self.phone_retry.isActive():return
        self.privacy_enabled=False;self.update_phone_keys()
        if self.phone_attempt>=self.MAX_PHONE_RETRIES:
            self.end_phone_session()
            QMessageBox.warning(self,"NOVA Phone Remote",reason+" Automatic reconnect attempts exhausted. Check the hotspot and authorized ADB connection, then click CONNECT PHONE.\n\n"+self.phone_output[-1200:])
            return
        self.phone_attempt+=1
        delay=min(10000,2000*self.phone_attempt)
        self.phone_button.setText("STOP PHONE")
        self.phone_button.setToolTip(f"Reconnecting in {delay//1000}s ({self.phone_attempt}/{self.MAX_PHONE_RETRIES}). Click to cancel.")
        self.phone_retry.start(delay)
    def end_phone_session(self):
        self.phone_requested=False;self.privacy_enabled=False;self.restore_display_pending=False
        self.phone_key_timer.stop();self.abort_phone_key();self.update_phone_keys()
        self.audio_restart_timer.stop();self.audio_switch_pending=False;self.update_audio_button()
        self.phone_retry.stop();self.phone_stable.stop();self.phone_probe_timeout.stop()
        self.phone_button.setText("CONNECT PHONE");self.phone_button.setToolTip("Start live phone viewer")
    def stop_phone_remote(self):
        self.end_phone_session()
        for process in (self.phone_remote,self.phone_probe):
            if process.state()!=QProcess.ProcessState.NotRunning:process.terminate()
if __name__=="__main__":
    main.NovaWindow=RemoteNova
    raise SystemExit(main.main())
