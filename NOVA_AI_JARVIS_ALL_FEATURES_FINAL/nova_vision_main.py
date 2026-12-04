"""Launch NOVA with integrated screen vision, preserving the existing UI."""
import re
import threading
import os
import win32gui
import win32process
from PyQt6.QtCore import Qt, QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QToolBar, QComboBox, QPushButton, QCheckBox, QDockWidget, QWidget, QVBoxLayout, QLabel, QPlainTextEdit
from PyQt6.QtGui import QPixmap
import io

import main as nova_main
from vision_pro import capture, ocr, controls, local_ai

class VisionSignals(QObject):
    hotkey = pyqtSignal()
    finished = pyqtSignal(str, str, bytes, bool)

def screen_mode(text):
    t = text.lower().strip().rstrip("?!")
    if re.search(r"\b(camera|webcam|phone|android|brightness|resolution|wallpaper)\b", t):
        return None
    if not (re.search(r"\b(screen|screenshot|active window|current window|foreground window)\b", t)
            or re.fullmatch(r"(?:which|what) application is (?:currently )?open", t)
            or re.fullmatch(r"tell me what (?:i should|to) click next", t)):
        return None
    if not re.match(r"^(?:please\s+)?(?:explain|analy[sz]e|read|extract|identify|describe|inspect|look|what|which|tell|help|find|show|check|detect|summari[sz]e)\b", t):
        return None
    if re.search(r"\b(cloud|groq)\b", t): return "Cloud AI (Groq)"
    if re.search(r"\b(ocr|extract text|read (?:the )?text)\b", t): return "Instant OCR"
    if re.search(r"\b(buttons|controls|ui elements)\b", t): return "Windows controls"
    return "Local AI"

class VisionNovaWindow(nova_main.NovaWindow):
    def __init__(self, orchestrator):
        super().__init__(orchestrator)
        self._vp_bus = VisionSignals(self)
        self._vp_bus.hotkey.connect(self._vp_global)
        self._vp_bus.finished.connect(self._vp_done)
        self._vp_busy = False
        self._vp_restore = None
        self._vp_live_target = None
        self._vp_hotkey = None
        self._vp_closed = False
        self._vp_toolbar = QToolBar("VISION PRO", self)
        self._vp_toolbar.setMovable(False)
        self._vp_toolbar.setStyleSheet("QToolBar{background:#101e29;border:1px solid #235368;padding:5px;spacing:7px} QLabel{color:#79e5d4;font-weight:bold} QPushButton{padding:7px;color:#dcf8ff;background:#193b4c;border:1px solid #38728a;border-radius:5px}")
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self._vp_toolbar)
        self._vp_toolbar.addWidget(QLabel(" VISION PRO "))
        self._vp_mode = QComboBox()
        self._vp_mode.addItems(["Local AI", "Instant OCR", "Windows controls", "Cloud AI (Groq)"])
        self._vp_toolbar.addWidget(self._vp_mode)
        ask = QPushButton("Analyze screen")
        ask.clicked.connect(lambda: self._vp_start("Explain this screen and the next useful step.", self._vp_mode.currentText(), True))
        self._vp_toolbar.addWidget(ask)
        self._vp_live = QCheckBox("Live OCR")
        self._vp_live.setToolTip("Capture only the selected foreground window every five seconds; stop if focus changes.")
        self._vp_toolbar.addWidget(self._vp_live)
        hint = QLabel(" Ctrl+Shift+F9 ")
        self._vp_toolbar.addWidget(hint)
        self._vp_dock = QDockWidget("Vision Pro / preview and result", self)
        pane = QWidget()
        layout = QVBoxLayout(pane)
        self._vp_preview = QLabel("Capture a screen to preview it here.")
        self._vp_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._vp_preview)
        self._vp_result = QPlainTextEdit()
        self._vp_result.setReadOnly(True)
        layout.addWidget(self._vp_result)
        self._vp_dock.setWidget(pane)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self._vp_dock)
        self._vp_dock.hide()
        self._vp_timer = QTimer(self)
        self._vp_timer.setInterval(5000)
        self._vp_timer.timeout.connect(self._vp_live_tick)
        self._vp_live.toggled.connect(self._vp_toggle_live)
        self._vp_dock.visibilityChanged.connect(self._vp_dock_visibility)
        try:
            import keyboard
            self._vp_hotkey = keyboard.add_hotkey("ctrl+shift+f9", self._vp_bus.hotkey.emit, trigger_on_release=True)
        except Exception as e:
            self.add_message("NOVA", "Vision shortcut unavailable: " + str(e) + ". Use Analyze screen instead.")
        self.add_message("NOVA", "Vision Pro ready. Ask me about your screen, or use Ctrl+Shift+F9 in another application. Local AI is the default; only explicit Cloud AI mode sends screenshots to Groq.")

    def send(self):
        # Voice transcription and the existing VISION quick button also call send().
        text = self.input.text().strip()
        mode = screen_mode(text)
        if mode is None:
            return super().send()
        self.input.clear()
        self._vp_mode.setCurrentText(mode)
        self._vp_start(text, mode, True)

    def _vp_global(self):
        self._vp_start("Explain the active application, visible errors, and the next useful step.", self._vp_mode.currentText(), False)

    def _vp_start(self, question, mode, delayed):
        if self._vp_busy or self._vp_closed:
            self.add_message("NOVA", "Vision is already analyzing a screen.")
            return
        if self._vp_live.isChecked():
            self._vp_live.setChecked(False)
        self._vp_busy = True
        self.add_message("YOU", question)
        self.set_state("THINKING")
        self._vp_restore = None
        if delayed:
            self._vp_restore = self.isMaximized()
            self.add_message("NOVA", "Switch to the target application within 3 seconds. Mode: " + mode)
            self.showMinimized()
            QTimer.singleShot(3000, lambda: self._vp_capture(question, mode, False))
        else:
            self._vp_capture(question, mode, False)

    def _vp_capture(self, question, mode, live):
        if self._vp_closed: return
        try:
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd or win32process.GetWindowThreadProcessId(hwnd)[1] == os.getpid():
                raise RuntimeError("Focus another application, then press Ctrl+Shift+F9.")
            if live and self._vp_live_target not in (None, hwnd):
                self._vp_live.setChecked(False)
                self._vp_busy = False
                return
            if live: self._vp_live_target = hwnd
            title = win32gui.GetWindowText(hwnd)
            # Take the screenshot before starting model inference.
            img = capture(hwnd)
        except Exception as e:
            self._vp_done("Capture failed: " + str(e), mode, b"", live)
            return
        def work():
            preview = b""
            try:
                thumb = img.copy()
                thumb.thumbnail((360, 220))
                buf = io.BytesIO()
                thumb.save(buf, format="PNG")
                preview = buf.getvalue()
                if mode == "Instant OCR":
                    img.thumbnail((1600, 1600))
                    answer = ocr(img)
                elif mode == "Windows controls":
                    import pythoncom
                    pythoncom.CoInitialize()
                    try: answer = controls(hwnd)
                    finally: pythoncom.CoUninitialize()
                elif mode == "Cloud AI (Groq)":
                    from core.vision import analyze_screen
                    answer = analyze_screen(question, image=img)
                else:
                    try:
                        answer = local_ai(img.copy(), question)
                    except Exception as e:
                        img.thumbnail((1600, 1600))
                        answer = "Local AI unavailable: " + str(e) + "\n\nOCR fallback (text only):\n" + ocr(img)
                answer = title + "\n\n" + str(answer)
            except Exception as e:
                answer = "Vision error: " + str(e)
            if not self._vp_closed:
                self._vp_bus.finished.emit(answer, mode, preview, live)
        threading.Thread(target=work, daemon=True).start()

    def _vp_done(self, answer, mode, preview, live):
        self._vp_busy = False
        if self._vp_closed: return
        if live and not self._vp_live.isChecked(): return
        self._vp_result.setPlainText(answer)
        if preview:
            pix = QPixmap()
            if pix.loadFromData(preview):
                self._vp_preview.setPixmap(pix)
        if live:
            return
        restore = self._vp_restore
        self._vp_restore = None
        self.add_message("NOVA", answer)
        self.set_state("READY")
        if restore is not None:
            if restore: self.showMaximized()
            else: self.showNormal()
            self._vp_dock.show()
        # A global hotkey result is added to chat without stealing focus.

    def _vp_toggle_live(self, enabled):
        if not enabled:
            self._vp_timer.stop()
            self._vp_live_target = None
            return
        if self._vp_busy:
            self._vp_live.setChecked(False)
            return
        self._vp_live_target = None
        self._vp_dock.show()
        self._vp_result.setPlainText("Switch to a target application. Live OCR starts in 5 seconds; switching apps stops it. Return to NOVA to read results.")
        self._vp_timer.start()

    def _vp_live_tick(self):
        if self._vp_busy or not self._vp_live.isChecked(): return
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd: return
        if win32process.GetWindowThreadProcessId(hwnd)[1] == os.getpid():
            if self._vp_live_target is not None: self._vp_live.setChecked(False)
            return
        if self._vp_live_target not in (None, hwnd):
            self._vp_live.setChecked(False)
            return
        self._vp_busy = True
        self._vp_capture("Read visible text", "Instant OCR", True)

    def _vp_dock_visibility(self, visible):
        if not visible and self._vp_live.isChecked():
            self._vp_live.setChecked(False)

    def closeEvent(self, event):
        self._vp_closed = True
        self._vp_timer.stop()
        if self._vp_hotkey is not None:
            try:
                import keyboard
                keyboard.remove_hotkey(self._vp_hotkey)
            except Exception: pass
        super().closeEvent(event)

if __name__ == "__main__":
    nova_main.NovaWindow = VisionNovaWindow
    raise SystemExit(nova_main.main())
