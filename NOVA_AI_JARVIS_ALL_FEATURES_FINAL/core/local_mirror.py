"""Private local Android screen viewer. TLS pin checked before sending pairing secret."""
import hashlib, hmac, ipaddress, json, os, queue, re, socket, ssl, struct, threading, time
from pathlib import Path
import win32crypt
from PyQt6.QtCore import QObject, pyqtSignal, Qt, QTimer
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QInputDialog, QSizePolicy)

PROFILE=Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"NOVA"/"local_mirror.dpapi"


def parse(ticket):
    prefix,address,pin,secret=ticket.strip().split("|")
    host,port=address.rsplit(":",1)
    ip=ipaddress.IPv4Address(host)
    if prefix!="NOVA1" or port!="18765" or not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        raise ValueError("Use a NOVA private-network pairing ticket.")
    if not re.fullmatch("[a-f0-9]{64}",pin) or not re.fullmatch("[a-f0-9]{32}",secret):
        raise ValueError("Invalid pairing ticket.")
    return str(ip),int(port),pin,secret

def recv_exact(s,n):
    out=bytearray()
    while len(out)<n:
        b=s.recv(n-len(out))
        if not b:raise ConnectionError("Phone disconnected")
        out.extend(b)
    return bytes(out)

def receive(s,maxsize):
    n=struct.unpack(">I",recv_exact(s,4))[0]
    if not 0<n<=maxsize:raise ValueError("Invalid local packet size")
    return recv_exact(s,n)

def send(s,obj):
    b=json.dumps(obj,ensure_ascii=False).encode()
    if len(b)>8192:raise ValueError("Request too large")
    s.sendall(struct.pack(">I",len(b))+b)

class Signals(QObject):
    frame=pyqtSignal(bytes,bool)
    state=pyqtSignal(str)
    ended=pyqtSignal(bool)

class Viewer(QLabel):
    gesture=pyqtSignal(str,dict)
    def __init__(self,*args):
        super().__init__(*args)
        self.scroll_x=0.0;self.scroll_y=0.0;self.last_scroll=0.0
    def wheelEvent(self,event):
        if self.point(event) is None:
            event.ignore();return
        pixel=event.pixelDelta();angle=event.angleDelta()
        dx=pixel.x()/24 if not pixel.isNull() else angle.x()/120
        dy=pixel.y()/24 if not pixel.isNull() else angle.y()/120
        if event.phase()==Qt.ScrollPhase.ScrollBegin:self.scroll_x=self.scroll_y=0.0
        self.scroll_x=max(-4.0,min(4.0,self.scroll_x+dx))
        self.scroll_y=max(-4.0,min(4.0,self.scroll_y+dy))
        now=time.monotonic()
        if now-self.last_scroll>=0.43 and max(abs(self.scroll_x),abs(self.scroll_y))>=0.5:
            horizontal=abs(self.scroll_x)>abs(self.scroll_y)
            delta=self.scroll_x if horizontal else self.scroll_y
            span=min(0.68,max(0.20,abs(delta)*0.30))
            shift=span/2 if delta>0 else -span/2
            args={"x":0.5-shift if horizontal else 0.5,"y":0.5 if horizontal else 0.5-shift,
                  "x2":0.5+shift if horizontal else 0.5,"y2":0.5 if horizontal else 0.5+shift}
            self.scroll_x=self.scroll_y=0.0;self.last_scroll=now
            self.gesture.emit("swipe",args)
        if event.phase()==Qt.ScrollPhase.ScrollEnd:self.scroll_x=self.scroll_y=0.0
        event.accept()
    def point(self,event):
        p=self.pixmap()
        if p is None or p.isNull():return None
        x=(event.position().x()-(self.width()-p.width())/2)/p.width()
        y=(event.position().y()-(self.height()-p.height())/2)/p.height()
        return (x,y) if 0<=x<=1 and 0<=y<=1 else None
    def mousePressEvent(self,event):
        self.origin=self.point(event) if event.button()==Qt.MouseButton.LeftButton else None
    def mouseReleaseEvent(self,event):
        start=getattr(self,"origin",None);end=self.point(event);self.origin=None
        if start is None or end is None:return
        args={"x":start[0],"y":start[1]}
        swipe=abs(end[0]-start[0])+abs(end[1]-start[1])>0.035
        if swipe:args.update(x2=end[0],y2=end[1])
        self.gesture.emit("swipe" if swipe else "tap",args)

class LocalDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle("NOVA | Local Hotspot Mirror");self.resize(620,650)
        layout=QVBoxLayout(self)
        label=QLabel("Phone hotspot ON • Laptop connected • No internet or ADB needed");label.setWordWrap(True);layout.addWidget(label)
        self.ticket=QLineEdit();self.ticket.setPlaceholderText("Paste new pairing ticket once (stored encrypted)");self.ticket.setEchoMode(QLineEdit.EchoMode.Password);layout.addWidget(self.ticket)
        self.address=QLabel("Device: not paired");layout.addWidget(self.address)
        self.state=QLabel("Pair / connect device on the phone first.");self.state.setWordWrap(True);layout.addWidget(self.state)
        row=QHBoxLayout();layout.addLayout(row)
        for name,fn in [("Connect",self.connect_saved),("Start screen sharing",self.request_screen),("Disconnect",self.disconnect),("Forget",self.forget)]:
            b=QPushButton(name);b.clicked.connect(fn);row.addWidget(b)
        self.screen=Viewer("Waiting for approved phone screen");self.screen.setStyleSheet("QLabel { background: #000; color: #ddd; border-radius: 8px; }");self.screen.setWordWrap(True);self.screen.setAlignment(Qt.AlignmentFlag.AlignCenter);self.screen.setMinimumSize(220,260);self.screen.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Expanding);layout.addWidget(self.screen,1)
        row=QHBoxLayout();layout.addLayout(row)
        self.unlock_button=QPushButton("Request unlock on phone");self.unlock_button.setEnabled(False);self.unlock_button.clicked.connect(self.request_unlock);row.addWidget(self.unlock_button)
        self.controls=[]
        for name,action in [("Back","back"),("Home","home"),("Recents","recents"),("Type","type")]:
            b=QPushButton(name);b.clicked.connect(lambda checked=False,a=action:self.control(a));row.addWidget(b);self.controls.append(b);b.setEnabled(False)
        hint=QLabel("Click to tap • Drag or two-finger touchpad scroll to swipe")
        hint.setWordWrap(True);layout.addWidget(hint)
        self.screen.gesture.connect(self.enqueue)
        self.bus=Signals(self);self.bus.frame.connect(self.draw);self.bus.state.connect(self.show_state);self.bus.ended.connect(self.ended)
        self.connected=False;self.device_state="unknown"
        self.retry_count=0;self.reopen_pending=False
        self.retry_timer=QTimer(self);self.retry_timer.setSingleShot(True);self.retry_timer.timeout.connect(self.retry_connection)
        self.stop=threading.Event();self.thread=None;self.commands=queue.Queue(maxsize=1);self.can_control=False;self.last_frame=0
        self.watch=QTimer(self);self.watch.timeout.connect(self.check_frame);self.watch.start(500)
        if PROFILE.exists():self.state.setText("Saved local pairing available. Connect when phone sharing is active.")

    def open_saved(self):
        self.retry_timer.stop();self.retry_count=0
        self.show();self.raise_();self.activateWindow()
        # Reattach only. A fresh MediaProjection session requires explicit approval.
        if self.thread is not None and self.stop.is_set():
            self.reopen_pending=True;self.state.setText("Reopening saved viewer...");return
        self.connect_saved()
    def retry_connection(self):
        if self.isVisible() and not self.stop.is_set() and self.thread is None and PROFILE.exists():
            self.connect_saved()
    def connect_saved(self):
        if self.thread is not None:
            if self.stop.is_set():self.reopen_pending=True
            return
        self.reopen_pending=False
        try:
            ticket=self.ticket.text().strip()
            if not ticket:
                if not PROFILE.exists():self.state.setText("Paste the new local pairing ticket once.");return
                ticket=win32crypt.CryptUnprotectData(PROFILE.read_bytes(),None,None,None,0)[1].decode()
            config=parse(ticket)
            self.address.setText("Saved hotspot: "+config[0]+":"+str(config[1]))
        except Exception as e:self.state.setText("Invalid or unavailable local ticket. Copy a new one from the phone.");return
        self.retry_timer.stop();self.connected=False;self.stop.clear();self.commands=queue.Queue(maxsize=1);self.state.setText("Connecting to phone hotspot...")
        self.thread=threading.Thread(target=self.run,args=(config,ticket),daemon=True);self.thread.start()

    def run(self,config,ticket):
        host,port,pin,secret=config
        stage="TCP connection";retry=False
        try:
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT);ctx.check_hostname=False;ctx.verify_mode=ssl.CERT_NONE;ctx.minimum_version=ssl.TLSVersion.TLSv1_2;ctx.maximum_version=ssl.TLSVersion.TLSv1_2
            with socket.create_connection((host,port),timeout=6) as raw:
                stage="TLS handshake";raw.settimeout(8)
                with ctx.wrap_socket(raw,server_hostname=host) as s:
                    stage="Certificate verification";s.settimeout(8);s.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                    actual=hashlib.sha256(s.getpeercert(binary_form=True)).hexdigest()
                    if not hmac.compare_digest(actual,pin):raise ValueError("Phone certificate changed. Pair again on the phone.")
                    stage="Pairing authentication";send(s,{"token":secret})
                    if not json.loads(receive(s,8192)).get("ok"):raise ValueError("Pairing rejected; use the new phone ticket")
                    PROFILE.parent.mkdir(parents=True,exist_ok=True)
                    tmp=PROFILE.with_suffix(".tmp");tmp.write_bytes(win32crypt.CryptProtectData(ticket.encode(),"NOVA local",None,None,None,0));tmp.replace(PROFILE)
                    stage="Device connection";self.bus.state.emit("Device connected securely.")
                    screen=False;next_status=0;approval_until=0;blocked=False
                    while not self.stop.is_set():
                        try:action,args=self.commands.get_nowait()
                        except queue.Empty:
                            action,args=("status",{}) if time.monotonic()>=next_status or not screen else ("frame",{})
                        if blocked and action not in ("status","frame","request_unlock"):
                            action,args="status",{}
                        send(s,{"action":action,"args":args})
                        reply=json.loads(receive(s,8192))
                        if action=="status" and reply.get("ok"):
                            state=reply.get("deviceState","unknown")
                            was_blocked=blocked
                            blocked=state in ("locked","screen_off")
                            screen=bool(reply.get("screen")) and not blocked;next_status=time.monotonic()+1.0
                            if blocked:
                                self.bus.state.emit("PHONE_OFF" if state=="screen_off" else "PHONE_LOCKED")
                                self.stop.wait(0.25);continue
                            if was_blocked and screen:
                                self.bus.state.emit("Device connected • unlocked, resuming live screen")
                            if screen:approval_until=0
                            elif time.monotonic()>=approval_until:self.bus.state.emit("Device connected • "+str(reply.get("model","Android"))+" • screen sharing off — Start screen sharing if needed")
                        elif action=="request_unlock":
                            self.bus.state.emit("UNLOCK_REQUEST:"+str(reply.get("message",reply.get("error","Request unavailable"))))
                        elif action=="request_screen" and reply.get("ok"):
                            approval_until=time.monotonic()+120
                            self.bus.state.emit(str(reply.get("message","Approve screen on phone")))
                        elif reply.get("frame"):
                            frame=receive(s,400000)
                            if not self.stop.is_set():self.bus.frame.emit(frame,bool(reply.get("controls")))
                        elif not reply.get("ok"):
                            state=reply.get("deviceState","")
                            if state in ("locked","screen_off"):
                                blocked=True;screen=False;self.bus.state.emit("PHONE_OFF" if state=="screen_off" else "PHONE_LOCKED")
                            else:self.bus.state.emit(str(reply.get("error","Phone rejected request")))
                        self.stop.wait(0.12 if screen else 0.5)
        except Exception as e:
            retry=isinstance(e,(OSError,ConnectionError)) and not isinstance(e,ssl.SSLCertVerificationError) and stage!="Pairing authentication"
            if not self.stop.is_set():self.bus.state.emit(stage+" failed: "+str(e))
        finally:self.bus.ended.emit(retry)

    def check_frame(self):
        if self.last_frame and time.monotonic()-self.last_frame>2:
            self.clear_frame();self.last_frame=0
    def show_state(self,s):
        if s.startswith("UNLOCK_REQUEST:"):
            self.unlock_button.setToolTip(s.split(":",1)[1]);self.screen.setText(s.split(":",1)[1]);return
        if s in ("PHONE_OFF","PHONE_LOCKED"):
            if self.device_state==s:return
            self.device_state=s;self.clear_frame();self.last_frame=0
            self.unlock_button.setEnabled(self.connected)
            while True:
                try:self.commands.get_nowait()
                except queue.Empty:break
            message="Phone screen off" if s=="PHONE_OFF" else "Phone locked"
            self.screen.setText(message+"\nUnlock on your phone to continue")
            self.state.setText("Connected locally • "+message);return
        self.device_state="unknown"
        self.unlock_button.setEnabled(False)
        self.state.setText(s)
        if "resuming live screen" in s:
            self.clear_frame();self.screen.setText("Resuming live screen...")
        if s.startswith("Device connected"):
            self.connected=True;self.retry_count=0
        if "screen sharing off" in s:self.clear_frame()
        if "Unlock" in s or "rotated" in s or "Capture" in s or "screen is off" in s:
            self.clear_frame()

    def draw(self,data,controls):
        if self.stop.is_set() or not self.isVisible():return
        p=QPixmap()
        if p.loadFromData(data):
            self.device_state="unlocked"
            self.unlock_button.setEnabled(False)
            self.screen.setPixmap(p.scaled(self.screen.size(),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
            self.last_frame=time.monotonic();self.can_control=controls
            for b in self.controls:b.setEnabled(controls)
            self.state.setText("Connected locally • "+("Interactive controls enabled" if controls else "View only"))

    def enqueue(self,action,args):
        if not self.can_control or self.stop.is_set() or time.monotonic()-self.last_frame>2:return
        try:self.commands.put_nowait((action,args))
        except queue.Full:pass
    def request_unlock(self):
        if not self.connected or self.stop.is_set() or self.thread is None or self.device_state not in ("PHONE_OFF","PHONE_LOCKED"):return
        try:self.commands.put_nowait(("request_unlock",{}))
        except queue.Full:pass
    def request_screen(self):
        if self.device_state in ("PHONE_OFF","PHONE_LOCKED"):
            self.state.setText("Unlock on your phone first.");return
        if not self.connected or self.thread is None:
            self.state.setText("Connect your device first.");return
        try:self.commands.put_nowait(("request_screen",{}))
        except queue.Full:pass
    def control(self,action):
        args={}
        if action=="type":
            text,ok=QInputDialog.getText(self,"Phone text","Replace focused non-password field:")
            if not ok:return
            args["text"]=text[:1000]
        self.enqueue(action,args)
    def clear_frame(self):
        self.unlock_button.setEnabled(False)
        self.can_control=False;self.screen.clear();self.screen.setText("Waiting for approved phone screen")
        for b in self.controls:b.setEnabled(False)
    def disconnect(self):
        self.retry_timer.stop();self.reopen_pending=False;self.connected=False;self.stop.set();self.clear_frame()
    def ended(self,retry):
        self.connected=False;self.thread=None;self.clear_frame()
        if self.reopen_pending and self.isVisible():
            self.reopen_pending=False;QTimer.singleShot(0,self.connect_saved);return
        if retry and not self.stop.is_set() and self.isVisible() and PROFILE.exists() and self.retry_count<3:
            self.retry_count+=1;self.retry_timer.start(3000*self.retry_count)
    def forget(self):
        self.disconnect()
        if self.thread is not None:
            self.state.setText("Disconnecting; click Forget again when disconnected.");return
        PROFILE.unlink(missing_ok=True);self.ticket.clear();self.state.setText("Local ticket forgotten. Revoke on phone to invalidate it.")
    def closeEvent(self,event):
        # Disconnect the viewer only; never stop the phone capture session.
        self.disconnect();super().closeEvent(event)
