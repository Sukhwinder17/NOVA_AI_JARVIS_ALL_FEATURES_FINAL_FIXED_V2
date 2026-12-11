"""NOVA Control: native digital instrument-panel design."""
STYLE = """
QMainWindow,QDialog,QWidget#root {background:#0b111b;color:#dce6f3;font-family:"Segoe UI";font-size:13px}
QWidget {color:#dce6f3;font-family:"Segoe UI";font-size:13px}
QFrame#navigation {background:#101a28;border-right:1px solid #26394e}
QFrame#workspace,QWidget#chatCanvas {background:#0b111b}
QFrame#topHeader {background:#101925;border-bottom:1px solid #30455e}
QFrame#bottomStatus {background:#101925;border-top:1px solid #30455e}
QFrame#toolSection,QFrame#composer,QFrame#consoleFrame,QFrame#telemetry {background:#101b2a;border:1px solid #293e55;border-radius:2px}
QLabel#brand {font-family:"Bahnschrift";font-size:34px;font-weight:700;color:#e6f1ff}
QLabel#brandSub,QLabel#micro,QLabel#clock,QLabel#metricCaption,QLabel#activity {font-family:"Consolas";font-size:11px;color:#829bb6}
QLabel#clock {color:#a8d3ff;font-size:14px}
QLabel#muted,QLabel#quick {color:#91a4bb;font-size:12px}
QLabel#panelTitle {font-family:"Bahnschrift";font-size:15px;font-weight:600;color:#c2d9f1}
QLabel#pageHeading {font-family:"Bahnschrift";font-size:29px;font-weight:600;color:#eff6ff}
QLabel#status {font-family:"Consolas";color:#79d4b0;font-size:12px;font-weight:600}
QLabel#metricValue {font-family:"Bahnschrift";font-size:25px;color:#e3efff;font-weight:600}
QPushButton {background:#17263a;border:1px solid #324b66;border-radius:3px;padding:8px 11px;color:#cbdff5;font-size:12px;font-weight:500}
QPushButton:hover {background:#203953;border-color:#5799db}
QPushButton:pressed {background:#294b6c}
QPushButton:disabled {color:#617286;background:#111d2b;border-color:#24364b}
QPushButton:checked {background:#163b60;border-color:#549ce8;color:#d7eaff}
QPushButton#navButton {text-align:left;background:transparent;border:1px solid transparent;border-radius:2px;padding:8px 7px;font-size:12px;color:#a5bad1}
QPushButton#navButton:hover {background:#182b40;color:#e3efff}
QPushButton#navButton:checked {background:#1a3654;border:1px solid #325a82;border-left:3px solid #71b9ff;color:#e1f0ff;font-weight:600}
QPushButton#sendButton {background:#85bfff;color:#091626;border:1px solid #85bfff;font-weight:700;padding:9px 18px}
QPushButton#sendButton:hover {background:#b6d9ff}
QLineEdit,QComboBox,QPlainTextEdit,QTextEdit,QTextBrowser,QListWidget {background:#0c1522;color:#e0ebfa;border:1px solid #304761;border-radius:3px;padding:8px;selection-background-color:#305c88;selection-color:#fff}
QLineEdit:focus,QComboBox:focus,QPlainTextEdit:focus {border:1px solid #85bfff}
QComboBox QAbstractItemView {background:#122136;color:#dce6f3;selection-background-color:#305c88}
QScrollArea {background:transparent;border:0}
QScrollArea > QWidget > QWidget {background:transparent}
QScrollBar:vertical {background:#101925;width:8px;margin:2px}
QScrollBar::handle:vertical {background:#355779;min-height:30px;border-radius:2px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent}
QFrame#bubbleNova {background:#121f30;border:1px solid #253d56;border-left:2px solid #579cdd;border-radius:2px}
QFrame#bubbleUser {background:#18283c;border:1px solid #344d67;border-left:2px solid #d3a36b;border-radius:2px}
QLabel#bubbleWho {font-family:"Consolas";font-size:11px;color:#8dc4ff;font-weight:700}
QFrame#bubbleUser QLabel#bubbleWho {color:#dfb27d}
QLabel#bubbleBody {font-size:14px;color:#dce8f5}
QListWidget::item {padding:8px;border-bottom:1px solid #273b52}
QListWidget::item:selected {background:#1a3b5b;color:#e8f3ff}
QSplitter::handle {background:#30455e;width:2px}
QToolTip {background:#17263a;color:#e0ebfa;border:1px solid #375777}
QProgressBar {background:#0a1421;border:1px solid #29445e;border-radius:0;height:6px;text-align:center}
QProgressBar::chunk {background:#72b3f6}
"""
