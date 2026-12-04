"""NOVA floating screen assistant. Extends the integrated launcher without editing UI."""
import sys
import os
import threading
import time
import queue
import io
from PyQt6.QtCore import QObject, pyqtSignal
import win32gui
import win32process
from PyQt6.QtCore import Qt, QTimer, QPoint
from PyQt6.QtWidgets import (
    QApplication, QWidget, QPushButton, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPlainTextEdit, QComboBox, QCheckBox
)
import nova_vision_main as integrated

STYLE = """
QWidget#panel { background: #0e1924; border: 1px solid #286779; border-radius: 15px; }
QLabel { color: #d9edf3; font: 12px 'Segoe UI'; }
QPushButton { background: #183748; color: #d9faff; border: 1px solid #35677a; border-radius: 8px; padding: 8px; font: 12px 'Segoe UI'; }
QPushButton:hover { background: #28566b; }
QPushButton:disabled { color: #85949b; }
QLineEdit, QPlainTextEdit, QComboBox { background: #09121c; color: #def5f7; border: 1px solid #2b5263; border-radius: 8px; padding: 8px; font: 13px 'Segoe UI'; }
"""

def external(hwnd):
    try:
        return bool(hwnd and win32gui.IsWindow(hwnd) and win32gui.IsWindowVisible(hwnd)
                    and not win32gui.IsIconic(hwnd)
                    and win32process.GetWindowThreadProcessId(hwnd)[1] != os.getpid()
                    and win32gui.GetWindowText(hwnd)
                    and win32gui.GetClassName(hwnd) not in ("Shell_TrayWnd", "Progman", "WorkerW", "ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS")
                    and not win32gui.GetWindowText(hwnd).lower().startswith(("command prompt", "windows powershell", "windows terminal", "nova ai")))
    except Exception:
        return False

class FastSignals(QObject):
    partial = pyqtSignal(str)

_fast_lock = threading.Lock()

def _bounded(fn, seconds):
    """One bounded accessibility probe; never block the Qt event loop."""
    results = queue.Queue(maxsize=1)
    if not _fast_lock.acquire(blocking=False):
        return ""
    def run():
        try:
            results.put_nowait(str(fn() or ""))
        except Exception:
            results.put_nowait("")
        finally:
            _fast_lock.release()
    threading.Thread(target=run, daemon=True).start()
    try:
        return results.get(timeout=seconds)
    except queue.Empty:
        return ""

def _visible_text(hwnd):
    import pythoncom
    pythoncom.CoInitialize()
    try:
        from pywinauto import Desktop
        root = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
        deadline = time.monotonic() + 1.1
        pending = [root]
        seen = set()
        lines = []
        count = 0
        while pending and count < 100 and time.monotonic() < deadline:
            item = pending.pop(0)
            count += 1
            try:
                info = item.element_info
                kind = info.control_type
                name = str(info.name or "").strip()
                if kind not in ("Edit", "Password") and name and name not in seen:
                    seen.add(name)
                    if kind in ("Text", "Document", "DataItem", "ListItem", "TabItem", "Button", "Hyperlink", "Window"):
                        lines.append(name[:240])
                if len(lines) >= 18: break
                if kind not in ("Edit", "Password"):
                    pending.extend(item.children()[:45])
            except Exception:
                continue
        return "\n".join(lines)
    finally:
        pythoncom.CoUninitialize()

class FloatingIcon(QPushButton):
    def __init__(self, owner):
        super().__init__("N")
        self.owner = owner
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(54, 54)
        self.setStyleSheet("QPushButton{background:#102b38;color:#7cf8df;border:2px solid #54b9b6;border-radius:27px;font:700 25px 'Segoe UI'} QPushButton:hover{background:#215166}")
        self.setToolTip("NOVA Vision • Click to ask • Drag to move")
        self.press_pos = None
        self.origin = None
        self.dragged = False

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.press_pos = event.globalPosition().toPoint()
            self.origin = self.pos()
            self.dragged = False
            self.owner._float_track()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.press_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            delta = event.globalPosition().toPoint() - self.press_pos
            if delta.manhattanLength() >= QApplication.startDragDistance():
                self.dragged = True
            if self.dragged:
                self.move(self.origin + delta)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.press_pos is not None:
            dragged = self.dragged
            self.press_pos = None
            if not dragged:
                self.owner._float_open()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

class FloatingNovaWindow(integrated.VisionNovaWindow):
    def __init__(self, orchestrator):
        super().__init__(orchestrator)
        self._float_target = None
        self._float_last = None
        self._float_request = False
        self._float_show_result = False
        self._float_icon = FloatingIcon(self)
        screen = QApplication.primaryScreen().availableGeometry()
        self._float_icon.move(screen.right()-74, screen.top()+screen.height()//2)
        self._float_panel = QWidget()
        self._float_panel.setObjectName("panel")
        self._float_panel.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                                         Qt.WindowType.WindowStaysOnTopHint)
        self._float_panel.setStyleSheet(STYLE)
        self._float_panel.resize(410, 460)
        layout = QVBoxLayout(self._float_panel)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(9)
        header = QHBoxLayout()
        title = QLabel("NOVA  /  ASK SCREEN")
        title.setStyleSheet("font-size:17px;font-weight:700;color:#7cf8df")
        header.addWidget(title, 1)
        close = QPushButton("×")
        close.setFixedWidth(36)
        close.clicked.connect(self._float_hide)
        header.addWidget(close)
        layout.addLayout(header)
        self._float_status = QLabel("Open an application first.")
        self._float_status.setWordWrap(True)
        layout.addWidget(self._float_status)
        self._float_mode = QComboBox()
        self._float_mode.addItems(["Fast answer", "Local AI", "Instant OCR", "Windows controls", "Cloud AI (Groq)"])
        self._float_mode.setToolTip("Fast answer: immediate app title, then bounded local text recognition. Local AI: full image reasoning. Cloud AI sends screenshots to Groq.")
        layout.addWidget(self._float_mode)
        row = QHBoxLayout()
        self._float_question = QLineEdit()
        self._float_question.setPlaceholderText("What's happening on this screen?")
        self._float_question.returnPressed.connect(self._float_ask)
        row.addWidget(self._float_question, 1)
        self._float_send = QPushButton("Ask")
        self._float_send.clicked.connect(self._float_ask)
        row.addWidget(self._float_send)
        layout.addLayout(row)
        self._float_answer = QPlainTextEdit()
        self._float_answer.setReadOnly(True)
        self._float_answer.setPlaceholderText("Your screen analysis will appear here.")
        layout.addWidget(self._float_answer, 1)
        bottom = QHBoxLayout()
        copy = QPushButton("Copy answer")
        copy.clicked.connect(lambda: QApplication.clipboard().setText(self._float_answer.toPlainText()))
        bottom.addWidget(copy)
        reopen = QPushButton("Open NOVA")
        reopen.clicked.connect(self._float_main)
        bottom.addWidget(reopen)
        layout.addLayout(bottom)
        self._float_enabled = QCheckBox("Floating icon")
        self._float_enabled.setChecked(True)
        self._float_toolbar = self._vp_toolbar.addWidget(self._float_enabled)
        self._float_enabled.toggled.connect(self._float_toggle)
        self._fast_signals = FastSignals(self)
        self._fast_signals.partial.connect(self._fast_partial)
        self._float_timer = QTimer(self)
        self._float_timer.setInterval(400)
        self._float_timer.timeout.connect(self._float_track)
        self._float_timer.start()
        self._float_icon.show()
        self.add_message("NOVA", "Floating Vision is ready. Click the N icon on any normal desktop application and ask What's happening? Captures only when requested.")

    def _float_track(self):
        hwnd = win32gui.GetForegroundWindow()
        if external(hwnd):
            self._float_last = hwnd

    def _float_toggle(self, enabled):
        if enabled:
            self._float_icon.show()
        else:
            self._float_hide()
            self._float_icon.hide()

    def _float_hide(self):
        self._float_show_result = False
        self._float_panel.hide()

    def _float_main(self):
        self._float_hide()
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _float_position(self):
        icon = self._float_icon
        screen = QApplication.screenAt(icon.geometry().center()) or QApplication.primaryScreen()
        rect = screen.availableGeometry()
        w,h = self._float_panel.width(),self._float_panel.height()
        x = icon.x() - w - 12
        if x < rect.left():
            x = icon.x()+icon.width()+12
        x = max(rect.left(), min(x, rect.right()-w+1))
        y = max(rect.top(), min(icon.y()-h//2, rect.bottom()-h+1))
        self._float_panel.move(x,y)

    def _float_open(self):
        if self._float_panel.isVisible():
            self._float_hide()
            return
        self._float_track()
        self._float_target = self._float_last if external(self._float_last) else None
        title = win32gui.GetWindowText(self._float_target) if self._float_target else "No target"
        self._float_status.setText("Target: "+title if self._float_target else "Focus another application, then click N.")
        self._float_position()
        self._float_panel.show()
        self._float_panel.raise_()
        self._float_panel.activateWindow()
        self._float_question.setFocus()

    def _float_ask(self):
        if self._vp_busy:
            self._float_status.setText("Vision is busy. Try after the current answer.")
            return
        hwnd = self._float_target
        if not external(hwnd):
            self._float_status.setText("Target unavailable. Close this panel, focus an app and click N again.")
            return
        question = self._float_question.text().strip() or "What's happening on this screen? Explain the visible content and next useful step."
        mode = self._float_mode.currentText()
        if self._vp_live.isChecked():
            self._vp_live.setChecked(False)
        self._float_request = True
        self._float_show_result = True
        self._vp_busy = True
        self._vp_restore = None
        self._float_send.setEnabled(False)
        self._float_icon.setText("…")
        self._float_status.setText("Analyzing "+win32gui.GetWindowText(hwnd))
        self._float_answer.setPlainText("Active application: " + win32gui.GetWindowText(hwnd) + "\n\nReading screen content...")
        self.add_message("YOU", question)
        self.set_state("THINKING")
        # Restore the explicitly selected app before capture. Never substitute another window.
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
        self._float_panel.hide()
        self._float_icon.hide()
        QTimer.singleShot(350, lambda: self._float_capture(hwnd, question, mode))

    def _float_capture(self, hwnd, question, mode):
        if self._vp_closed:
            return
        if external(hwnd) and win32gui.GetForegroundWindow() != hwnd:
            try:
                win32gui.SetForegroundWindow(hwnd)
            except Exception:
                pass
        if not external(hwnd) or win32gui.GetForegroundWindow() != hwnd:
            self._vp_done("Capture cancelled: the selected app is no longer in front. Focus it and click N again.", mode, b"", False)
            return
        # Base capture grabs pixels synchronously before starting the inference worker.
        self._vp_capture(question, mode, False)

    def _fast_partial(self, text):
        if self._float_request and not self._vp_closed:
            self._float_answer.setPlainText(text)

    def _fast_capture(self, question):
        """Fast local summary: app title now, bounded UIA, then small OCR if needed."""
        hwnd = win32gui.GetForegroundWindow()
        if not external(hwnd):
            self._vp_done("Focus another application and try again.", "Fast answer", b"", False)
            return
        title = win32gui.GetWindowText(hwnd)
        try:
            img = integrated.capture(hwnd)
            img.thumbnail((1000, 1000))
        except Exception as e:
            self._vp_done("Active application: " + title + "\nCapture failed: " + str(e), "Fast answer", b"", False)
            return
        self._fast_partial("Active application: " + title + "\n\nChecking visible text and controls...")
        # Restore the panel after capturing, before any slow recognition.
        if self._float_show_result and self._float_enabled.isChecked():
            self._float_position()
            self._float_panel.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self._float_panel.show()
            self._float_panel.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        def work():
            try:
                lines = _bounded(lambda: _visible_text(hwnd), 1.6)
                source = "Accessible application text"
                if len(lines.strip()) < 100:
                    self._fast_signals.partial.emit("Active application: " + title + "\n\n" + (lines or "No accessible text yet.") + "\n\nChecking screenshot text...")
                    # A single bounded worker avoids piling up OCR jobs on slow machines.
                    extra = _bounded(lambda: integrated.ocr(img.copy()), 4.0)
                    if extra and extra != "No readable text detected.":
                        lines = extra
                        source = "Screenshot text"
                if lines:
                    answer = "Active application: " + title + "\n\n" + source + ":\n" + lines[:2400]
                else:
                    answer = "Active application: " + title + "\n\nNo reliable text was available within the fast-mode time limit."
                answer += "\n\nFast mode reads text and controls, not full visual reasoning. For a detailed answer to your question, select Local AI."
            except Exception as e:
                answer = "Active application: " + title + "\nFast recognition failed: " + str(e)
            if not self._vp_closed:
                self._vp_bus.finished.emit(answer, "Fast answer", b"", False)
        threading.Thread(target=work, daemon=True).start()

    def _vp_capture(self, question, mode, live):
        # Hide both overlays during all screenshots, including the inherited hotkey.
        icon_visible = self._float_icon.isVisible()
        panel_visible = self._float_panel.isVisible()
        self._float_icon.hide()
        self._float_panel.hide()
        try:
            if mode == 'Fast answer' and not live:
                self._fast_capture(question)
            else:
                super()._vp_capture(question, mode, live)
        finally:
            if self._float_enabled.isChecked() and (icon_visible or self._float_request):
                self._float_icon.show()
            if panel_visible and not self._float_request and not live:
                self._float_panel.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
                self._float_panel.show()
                self._float_panel.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)

    def _vp_done(self, answer, mode, preview, live):
        floating = self._float_request and not live
        super()._vp_done(answer, mode, preview, live)
        if not floating:
            return
        self._float_request = False
        if self._vp_closed:
            return
        self._float_send.setEnabled(True)
        self._float_icon.setText("N")
        self._float_status.setText("Answer • "+mode)
        self._float_answer.setPlainText(answer)
        if self._float_enabled.isChecked():
            self._float_icon.show()
            if self._float_show_result:
                self._float_position()
                self._float_panel.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
                self._float_panel.show()
                self._float_panel.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)

    def closeEvent(self, event):
        self._float_timer.stop()
        self._float_icon.close()
        self._float_panel.close()
        super().closeEvent(event)

if __name__ == "__main__":
    # Hide only our attached classic console, never an unrelated terminal window.
    try:
        import ctypes
        console = ctypes.windll.kernel32.GetConsoleWindow()
        if console and win32gui.GetClassName(console) == "ConsoleWindowClass":
            ctypes.windll.user32.ShowWindow(console, 0)
    except Exception:
        pass
    integrated.nova_main.NovaWindow = FloatingNovaWindow
    raise SystemExit(integrated.nova_main.main())
