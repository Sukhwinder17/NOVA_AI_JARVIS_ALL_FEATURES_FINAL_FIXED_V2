"""Shared NOVA Workspace visual language."""
STYLE = """
QMainWindow,QDialog,QWidget#root {background:#191a1c;color:#e8e4dc;font-family:"Segoe UI";font-size:13px}
QWidget {color:#e8e4dc;font-family:"Segoe UI";font-size:13px}
QFrame#navigation {background:#202123;border-right:1px solid #37383b}
QFrame#workspace,QWidget#chatCanvas {background:#191a1c}
QFrame#topHeader {background:#191a1c;border-bottom:1px solid #37383b}
QFrame#bottomStatus {background:#202123;border-top:1px solid #37383b}
QFrame#toolSection,QFrame#composer {background:#222326;border:1px solid #393a3d;border-radius:8px}
QLabel#brand {font-size:31px;font-weight:800;color:#efe8dc}
QLabel#brandSub,QLabel#muted,QLabel#quick,QLabel#activity {color:#a8a6a0;font-size:12px}
QLabel#section {font-size:25px;font-weight:650;color:#eee9e0}
QLabel#panelTitle {font-size:14px;font-weight:600;color:#d8d4cc}
QLabel#pageHeading {font-size:28px;font-weight:650;color:#eee9e0}
QLabel#status {color:#a9c5a1;font-size:12px;font-weight:600}
QPushButton {background:#292b2d;border:1px solid #414245;border-radius:6px;padding:8px 12px;color:#e7e3dc;font-size:12px;font-weight:500}
QPushButton:hover {background:#37393b;border-color:#626362}
QPushButton:pressed {background:#454744}
QPushButton:disabled {color:#777;background:#232426;border-color:#323335}
QPushButton:checked {background:#3c463b;border-color:#7f9577;color:#dce9d6}
QPushButton#navButton {text-align:left;background:transparent;border:0;border-radius:5px;padding:10px 13px;font-size:13px;color:#b9b8b3}
QPushButton#navButton:hover {background:#2c2e30;color:#f4f0e9}
QPushButton#navButton:checked {background:#363c34;color:#e1eddb;font-weight:600}
QPushButton#sendButton {background:#c6d4b9;color:#202a1f;border:1px solid #c6d4b9;font-weight:700;padding:9px 19px}
QPushButton#sendButton:hover {background:#dce7d1}
QLineEdit,QComboBox,QPlainTextEdit,QTextEdit,QTextBrowser,QListWidget {background:#222326;color:#e8e4dc;border:1px solid #414245;border-radius:5px;padding:8px;selection-background-color:#54644c;selection-color:#fff}
QLineEdit:focus,QComboBox:focus,QPlainTextEdit:focus {border:1px solid #a9bd9e}
QComboBox QAbstractItemView {background:#292b2d;color:#eee;selection-background-color:#485342}
QScrollArea {background:transparent;border:0}
QScrollArea > QWidget > QWidget {background:transparent}
QScrollBar:vertical {background:transparent;width:9px;margin:2px}
QScrollBar::handle:vertical {background:#555854;min-height:30px;border-radius:4px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {background:transparent}
QFrame#bubbleNova {background:transparent;border:0}
QFrame#bubbleUser {background:#292b2d;border:1px solid #383a3b;border-radius:7px}
QLabel#bubbleWho {font-size:11px;color:#b6c5ad;font-weight:700}
QLabel#bubbleBody {font-size:14px;color:#e9e5dd}
QListWidget::item {padding:9px;border-bottom:1px solid #37383a}
QListWidget::item:selected {background:#3a4538;color:#f5f1e9}
QSplitter::handle {background:#393a3d;width:2px}
QToolTip {background:#303230;color:#f0ece4;border:1px solid #555}
"""
