from PyQt6.QtWidgets import (QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QPlainTextEdit, QPushButton, QScrollArea,
    QStackedWidget, QVBoxLayout, QWidget)
from PyQt6.QtCore import Qt

from waha_connection_panel import WahaConnectionPanel


# Action, sidebar label, instructions, visible inputs, button label
FEATURES = [
    ("chats", "Recent chats", "Select Show chats to see your recent conversations. Copy a chat ID to use it in another feature.", (), "Show chats"),
    ("contacts", "Contacts", "Select Show contacts to list saved names and their WhatsApp IDs.", (), "Show contacts"),
    ("history", "Chat history", "Enter a chat ID from Recent chats to read its latest messages.", ("recipient",), "Read history"),
    ("send", "Send a message", "Enter the recipient and your message. Review the confirmation before sending.", ("recipient", "message"), "Review message"),
    ("media", "Send a file", "Enter the recipient and choose a local file up to 15 MB. Confirm to send it.", ("recipient", "file_path"), "Review file"),
    ("summary", "AI summary", "Enter a chat ID. Your configured AI provider uses recent messages to summarize the conversation.", ("recipient",), "Summarize chat"),
    ("draft", "Draft a reply", "Enter a chat ID to generate a suggested reply with your AI provider. Copy the draft into Send a message to edit and send it.", ("recipient",), "Generate draft"),
    ("schedule", "Schedule a message", "Enter the recipient, message, and future time with its timezone. Confirm the schedule and keep NOVA open and unlocked.", ("recipient", "message", "send_at"), "Review schedule"),
    ("scheduled", "Scheduled messages", "Show your scheduled messages and copy a job ID to resume or cancel one.", (), "Show scheduled messages"),
    ("resume", "Resume a missed send", "Paste a missed job ID from Scheduled messages. Confirm to send it now.", ("id",), "Review missed send"),
    ("cancel", "Cancel a schedule", "Paste the pending or missed job ID from Scheduled messages to cancel it.", ("id",), "Cancel schedule"),
    ("connection", "Connection and sync", "Check the connection, pair your phone, or sync recent conversations into NOVA.", (), ""),
]


class WhatsAppFeatures(QWidget):
    def __init__(self, on_sync):
        super().__init__()
        layout = QHBoxLayout(self)
        self.sidebar = QListWidget()
        self.sidebar.setAccessibleName("WhatsApp features")
        self.sidebar.setFixedWidth(205)
        self.sidebar.setStyleSheet("QListWidget::item {padding:6px} QListWidget::item:selected {background:#16495a;color:white}")
        self.sidebar.addItems([feature[1] for feature in FEATURES])
        layout.addWidget(self.sidebar)
        right = QVBoxLayout()
        layout.addLayout(right, 1)
        self.heading = QLabel()
        self.heading.setStyleSheet("font-size:22px;font-weight:bold")
        self.help = QLabel()
        self.help.setWordWrap(True)
        right.addWidget(self.heading)
        right.addWidget(self.help)
        self.pages = QStackedWidget()
        right.addWidget(self.pages, 1)
        page = QWidget()
        content = QVBoxLayout(page)
        self.form = QFormLayout()
        content.addLayout(self.form)
        self.fields = {}
        for key, label, hint in [
            ("recipient", "Recipient", "Exact contact name, international number or chat ID"),
            ("message", "Message", "Type your message"),
            ("file_path", "File", "Choose a file or enter its full path"),
            ("send_at", "Send at", "Example: 2027-01-15T18:30:00+05:30"),
            ("id", "Job ID", "Copy the ID from Scheduled messages"),
        ]:
            field = QPlainTextEdit() if key == "message" else QLineEdit()
            field.setPlaceholderText(hint)
            field.setAccessibleName(label)
            if key == "message":
                field.setMaximumHeight(82)
            self.fields[key] = field
            self.form.addRow(label, field)
        self.browse = QPushButton("Choose file…")
        self.browse.clicked.connect(self.choose_file)
        content.addWidget(self.browse)
        self.run = QPushButton()
        self.run.clicked.connect(self.run_feature)
        content.addWidget(self.run)
        content.addWidget(QLabel("Results"))
        self.results = QPlainTextEdit()
        self.results.setReadOnly(True)
        self.results.setAccessibleName("WhatsApp results")
        content.addWidget(self.results, 1)
        self.pages.addWidget(page)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.connection = WahaConnectionPanel(on_import_refresh=on_sync)
        scroll.setWidget(self.connection)
        self.pages.addWidget(scroll)
        self.sidebar.currentRowChanged.connect(self.select_feature)
        self.sidebar.setCurrentRow(0)

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a file to send")
        if path:
            self.fields["file_path"].setText(path)

    def select_feature(self, index):
        action, title, help_text, inputs, button = FEATURES[index]
        self.heading.setText(title)
        self.help.setText(help_text)
        for key, field in self.fields.items():
            self.form.setRowVisible(field, key in inputs)
        self.browse.setVisible("file_path" in inputs)
        self.pages.setCurrentIndex(int(action == "connection"))
        self.run.setText(button)
        self.results.clear()

    def run_feature(self):
        from actions.whatsapp_manager import whatsapp_manager
        action, _, _, inputs, _ = FEATURES[self.sidebar.currentRow()]
        parameters = {"action": action}
        for key in inputs:
            field = self.fields[key]
            value = field.toPlainText() if key == "message" else field.text()
            if not value.strip():
                self.results.setPlainText("Enter " + field.accessibleName() + " to continue.")
                field.setFocus()
                return
            parameters[key] = value.strip()
        result = whatsapp_manager(parameters)
        if action in ("chats", "history") and result.startswith("["):
            import ast
            try:
                rows = ast.literal_eval(result)
                result = "\n\n".join("  ·  ".join(str(cell) for cell in row if cell is not None) for row in rows) or "No conversations or messages returned."
            except (ValueError, SyntaxError):
                pass
        self.results.setPlainText(result)
