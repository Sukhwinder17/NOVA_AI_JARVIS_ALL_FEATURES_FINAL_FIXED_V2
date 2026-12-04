"""NOVA Vision Pro: standalone, opt-in Windows vision companion."""
import sys, io, base64, json, urllib.request, threading, ctypes
from PIL import ImageGrab
from PyQt6.QtCore import Qt, QTimer, QObject, pyqtSignal
from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QPlainTextEdit, QLineEdit, QComboBox, QCheckBox
from PyQt6.QtGui import QPixmap
import win32gui, win32process, os
from concurrent.futures import ThreadPoolExecutor

def capture(hwnd):
    if not hwnd or not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
        raise RuntimeError("Select a visible application first.")
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    if pid == os.getpid():
        raise RuntimeError("Select another application.")
    import win32api
    x,y,r,b = win32gui.GetWindowRect(hwnd)
    vx,vy,w,h = [win32api.GetSystemMetrics(i) for i in (76,77,78,79)]
    return ImageGrab.grab(bbox=(max(x,vx),max(y,vy),min(r,vx+w),min(b,vy+h)),all_screens=True).convert("RGB")

ocr_engine = None
def ocr(img):
    global ocr_engine
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR
    if ocr_engine is None: ocr_engine = RapidOCR()
    rows,_ = ocr_engine(np.array(img)[:,:,::-1].copy())
    return "\n".join(str(row[1]) for row in (rows or [])) or "No readable text detected."

def controls(hwnd):
    from pywinauto import Desktop
    window = Desktop(backend="uia").window(handle=hwnd)
    return "\n".join(f"{c.element_info.control_type}: {c.window_text()}" for c in window.descendants()[:100] if c.window_text()) or "No accessible named controls."

def local_ai(img, question):
    img.thumbnail((1280, 1280))
    buf=io.BytesIO(); img.save(buf,format="JPEG",quality=85)
    payload={"model":"qwen3-vl:2b-instruct","stream":False,"messages":[{"role":"user","content":question,"images":[base64.b64encode(buf.getvalue()).decode()]}],"options":{"num_predict":512}}
    req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=120) as res:
        return json.load(res)["message"]["content"]

class Bus(QObject):
    trigger=pyqtSignal()
    result=pyqtSignal(str,bytes)
class Vision(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NOVA | Vision Pro")
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(520,650)
        self.setStyleSheet("QWidget{background:#101820;color:#e2f0f5;font:13px 'Segoe UI'} QPushButton,QComboBox,QLineEdit{background:#20323e;border:1px solid #395564;border-radius:7px;padding:9px} QPushButton:hover{background:#315564} QPlainTextEdit{background:#0a1118;border:1px solid #395564;border-radius:8px;padding:8px}")
        self.bus=Bus(); self.bus.trigger.connect(self.run); self.bus.result.connect(self.done)
        self.pool=ThreadPoolExecutor(max_workers=1); self.busy=False; self.target=None
        layout=QVBoxLayout(self)
        title=QLabel("NOVA  /  VISION PRO"); title.setStyleSheet("font-size:23px;font-weight:700;color:#73e5d4"); layout.addWidget(title)
        self.status=QLabel("Focus an app and press Ctrl+Shift+F9"); layout.addWidget(self.status)
        self.mode=QComboBox(); self.mode.addItems(["Instant OCR","Windows controls","Local AI analysis","Cloud AI (Groq)"]); layout.addWidget(self.mode)
        self.question=QLineEdit("Explain the screen, errors and next useful step."); layout.addWidget(self.question)
        row=QHBoxLayout(); layout.addLayout(row)
        b=QPushButton("Capture in 3 seconds"); b.clicked.connect(self.delayed); row.addWidget(b)
        self.live=QCheckBox("Live OCR (5 sec)"); row.addWidget(self.live)
        self.preview=QLabel(); self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter); self.preview.setMinimumHeight(150); layout.addWidget(self.preview)
        self.output=QPlainTextEdit(); self.output.setReadOnly(True); layout.addWidget(self.output,1)
        copy=QPushButton("Copy analysis"); copy.clicked.connect(lambda: QApplication.clipboard().setText(self.output.toPlainText())); layout.addWidget(copy)
        self.timer=QTimer(self); self.timer.setInterval(5000); self.timer.timeout.connect(self.live_tick)
        self.live.toggled.connect(self.toggle_live)
        import keyboard
        self.hotkey=keyboard.add_hotkey("ctrl+shift+f9",self.bus.trigger.emit,trigger_on_release=True)
    def toggle_live(self, enabled):
        if enabled:
            self.mode.setCurrentIndex(0); self.timer.start(); self.status.setText("Live OCR enabled; only foreground apps are sampled.")
        else: self.timer.stop()
    def live_tick(self):
        if self.live.isChecked() and self.mode.currentIndex()==0: self.run()
    def delayed(self):
        self.hide(); QTimer.singleShot(3000,self.run)
    def run(self):
        if self.busy: return
        hwnd=win32gui.GetForegroundWindow()
        if not hwnd: return
        _,pid=win32process.GetWindowThreadProcessId(hwnd)
        if pid==os.getpid():
            self.status.setText("Focus another app first."); return
        mode=self.mode.currentIndex(); question=self.question.text()
        self.busy=True; self.status.setText("Analyzing: "+win32gui.GetWindowText(hwnd))
        def work():
            preview=b""
            try:
                img=capture(hwnd)
                thumb=img.copy(); thumb.thumbnail((480,200)); buf=io.BytesIO(); thumb.save(buf,format="PNG"); preview=buf.getvalue()
                if mode==0: answer=ocr(img)
                elif mode==1: answer=controls(hwnd)
                elif mode==2: answer=local_ai(img,question)
                else:
                    from core.vision import analyze_screen
                    answer=analyze_screen(question,image=img)
            except Exception as e: answer="Vision error: "+str(e)
            self.bus.result.emit(str(answer),preview)
        self.pool.submit(work)
    def done(self, answer, preview):
        self.busy=False; self.status.setText("Ready • Ctrl+Shift+F9"); self.output.setPlainText(answer)
        if preview:
            pix=QPixmap(); pix.loadFromData(preview); self.preview.setPixmap(pix)
        if not self.live.isChecked(): self.show()
    def closeEvent(self,event):
        self.timer.stop()
        import keyboard
        keyboard.remove_hotkey(self.hotkey)
        self.pool.shutdown(wait=False,cancel_futures=True)
        super().closeEvent(event)
if __name__=="__main__":
    try: ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception: pass
    app=QApplication(sys.argv); app.setQuitOnLastWindowClosed(False)
    window=Vision(); app.setQuitOnLastWindowClosed(True); window.show(); sys.exit(app.exec())
