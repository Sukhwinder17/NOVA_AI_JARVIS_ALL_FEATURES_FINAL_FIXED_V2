"""NOVA Email Intelligence: native dashboard, no separate server."""
from __future__ import annotations
import hashlib
import threading
from pathlib import Path
from PyQt6.QtCore import Qt, QObject, QTimer, QSettings, pyqtSignal
from PyQt6.QtWidgets import (QDialog,QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,
    QPushButton,QComboBox,QLineEdit,QPlainTextEdit,QListWidget,QListWidgetItem,QSplitter,
    QMessageBox,QCheckBox,QInputDialog,QFileDialog,QSystemTrayIcon,QStyle)
from . import email_intelligence as intel
from . import email_manager as mail

STYLE = """
QDialog,QWidget {background:#081019;color:#d9edf5;font:13px 'Segoe UI'}
QLabel {color:#d9edf5}
QPushButton,QComboBox,QLineEdit {background:#112735;color:#d9f8ff;border:1px solid #294958;border-radius:6px;padding:7px}
QPushButton:hover {background:#214656}
QPushButton:disabled {color:#657d88;background:#101b25}
QListWidget,QPlainTextEdit {background:#0c1923;color:#d9edf5;border:1px solid #284654;border-radius:6px;padding:6px}
QListWidget::item {padding:8px;border-bottom:1px solid #213643}
QListWidget::item:selected {background:#204a5b;color:#fff}
"""
FILTERS=("All loaded","Unread","Priority","Deadlines","Possible replies","Follow-up","Suspicious indicators","Attachments","Starred")+intel.CATEGORIES

class Bus(QObject):
    result=pyqtSignal(str,object,str)

class EmailDashboard(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner=owner; self.closed=False; self.busy=False
        self.rows=[]; self.filtered=[]; self.page=None; self.loaded_account=""; self.loaded_query=""
        self.seen={}; self.settings=QSettings("NOVA","EmailIntelligence")
        self.bus=Bus(self); self.bus.result.connect(self.finished_work)
        self.setWindowTitle("NOVA | Email Intelligence")
        self.resize(1150,720); self.setStyleSheet(STYLE)
        root=QVBoxLayout(self)
        header=QLabel("EMAIL INTELLIGENCE"); header.setStyleSheet("font-size:23px;font-weight:700;color:#8de8f5")
        root.addWidget(header)
        top=QHBoxLayout(); root.addLayout(top)
        self.account=QComboBox(); top.addWidget(self.account,2)
        self.query=QLineEdit();self.query.setPlaceholderText("Gmail search: internship, is:unread, from:...");top.addWidget(self.query,3)
        self.refresh_button=self.button("Search / refresh",self.refresh,top)
        self.query.returnPressed.connect(self.refresh)
        self.next_button=self.button("Load more",self.more,top)
        self.live=QCheckBox("Live alerts");self.live.setToolTip("Check newest inbox messages every 60 seconds while dashboard is open.");top.addWidget(self.live)
        self.metrics=QLabel("Connect Gmail to load messages.");self.metrics.setWordWrap(True);root.addWidget(self.metrics)
        split=QSplitter(Qt.Orientation.Horizontal);root.addWidget(split,1)
        sidebar=QWidget();sl=QVBoxLayout(sidebar)
        self.filter=QListWidget();self.filter.addItems(FILTERS);sl.addWidget(self.filter)
        self.filter.setCurrentRow(0);split.addWidget(sidebar)
        center=QWidget();cl=QVBoxLayout(center)
        self.local_search=QLineEdit();self.local_search.setPlaceholderText("Filter loaded messages");cl.addWidget(self.local_search)
        self.list=QListWidget();cl.addWidget(self.list,1);split.addWidget(center)
        detail=QWidget();dl=QVBoxLayout(detail)
        self.title=QLabel("Select an email");self.title.setWordWrap(True);self.title.setTextFormat(Qt.TextFormat.PlainText);dl.addWidget(self.title)
        self.meta=QLabel("");self.meta.setWordWrap(True);self.meta.setTextFormat(Qt.TextFormat.PlainText);dl.addWidget(self.meta)
        self.body=QPlainTextEdit();self.body.setReadOnly(True);dl.addWidget(self.body,1)
        tools=QGridLayout();dl.addLayout(tools);self.actions=[]
        for i,(label,fn) in enumerate([("AI summary",lambda:self.analyze("summary")),("Smart reply",lambda:self.analyze("reply")),("Check risk",lambda:self.analyze("risk")),("Mark read / unread",self.mark_read),("Star / unstar",self.star),("Archive",lambda:self.modify("archive")),("Move to trash",lambda:self.modify("trash")),("Follow-up / done",self.follow),("Sender history",self.history),("Save attachment",self.attachment),("Set reminder",self.reminder),("Reply manually",self.manual_reply)]):
            b=QPushButton(label);b.clicked.connect(fn);tools.addWidget(b,i//3,i%3);self.actions.append(b)
        self.ai_provider=QComboBox();self.ai_provider.addItems(["groq","gemini","xkiro","openrouter","ollama"])
        dl.addWidget(QLabel("AI provider (only used when you approve an analysis)"));dl.addWidget(self.ai_provider)
        self.analysis=QPlainTextEdit();self.analysis.setReadOnly(True);self.analysis.setPlaceholderText("AI summary, draft or risk analysis appears here.");dl.addWidget(self.analysis,1)
        split.addWidget(detail);split.setSizes([170,350,570])
        self.status=QLabel("Ready");self.status.setWordWrap(True);self.status.setTextFormat(Qt.TextFormat.PlainText);root.addWidget(self.status)
        self.account.currentIndexChanged.connect(self.account_changed)
        self.filter.currentRowChanged.connect(self.render)
        self.local_search.textChanged.connect(self.render)
        self.list.currentRowChanged.connect(self.show_selected)
        self.timer=QTimer(self);self.timer.setInterval(60000);self.timer.timeout.connect(self.poll)
        self.live.toggled.connect(self.live_changed)
        self.tray=QSystemTrayIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxInformation),self)
        self.update_controls()

    def button(self,label,fn,layout):
        b=QPushButton(label);b.clicked.connect(fn);layout.addWidget(b);return b

    def open_dashboard(self):
        if self.closed:return
        self.show();self.raise_();self.activateWindow()
        if self.busy:return
        previous=self.account.currentText()
        self.account.blockSignals(True);self.account.clear();self.account.addItems(intel.gmail_accounts())
        idx=self.account.findText(previous)
        if idx>=0:self.account.setCurrentIndex(idx)
        self.account.blockSignals(False)
        self.account_changed()

    def account_changed(self,*_):
        if self.busy:return
        self.rows=[];self.page=None;self.loaded_account="";self.loaded_query=""
        self.render()
        if self.account.currentText():self.refresh()
        else:self.status.setText("No authorized Gmail account. Type Connect email in NOVA first.")

    def selected(self):
        i=self.list.currentRow()
        return self.filtered[i] if 0<=i<len(self.filtered) else None

    def key(self,row):
        return "followup/"+hashlib.sha256((self.loaded_account+"\0"+row["id"]).encode()).hexdigest()

    def tracked(self,row):
        return self.settings.value(self.key(row),False,type=bool)

    def render(self,*_):
        old=self.selected();mid=old["id"] if old else None
        name=self.filter.currentItem().text() if self.filter.currentItem() else "All loaded"
        q=self.local_search.text().strip().lower()
        def match(r):
            tests={"All loaded":True,"Unread":"UNREAD" in r["labels"],"Priority":r["urgent"],
                "Deadlines":bool(r["deadline"]),"Possible replies":r["possible_reply"],"Follow-up":self.tracked(r),
                "Suspicious indicators":r["suspicious"],"Attachments":bool(r["attachments"]),"Starred":"STARRED" in r["labels"]}
            return tests.get(name,r["category"]==name) and (not q or q in (r["subject"]+" "+r["from"]+" "+r["body"]).lower())
        self.filtered=[r for r in self.rows if match(r)]
        self.list.blockSignals(True);self.list.clear();idx=-1
        for i,r in enumerate(self.filtered):
            text=("● " if "UNREAD" in r["labels"] else "")+r["subject"]+"\n"+r["from"][:90]+"\n"+r["category"]+("  |  Priority" if r["urgent"] else "")+("  |  Follow-up" if self.tracked(r) else "")
            self.list.addItem(QListWidgetItem(text))
            if r["id"]==mid:idx=i
        if idx<0 and self.filtered:idx=0
        self.list.setCurrentRow(idx);self.list.blockSignals(False)
        c=intel.counts(self.rows)
        self.metrics.setText(f"Loaded {c['total']}   •   Unread {c['unread']}   •   Priority {c['urgent']}   •   Deadlines {c['deadlines']}   •   Showing {len(self.filtered)}\n"+"  |  ".join(f"{k}: {v}" for k,v in c["categories"].items()))
        self.show_selected()

    def show_selected(self,*_):
        r=self.selected()
        self.analysis.clear()
        if not r:
            self.title.setText("Select an email");self.meta.clear();self.body.clear()
        else:
            self.title.setText(r["subject"])
            self.meta.setText(r["from"]+"\n"+r["date"]+"\n"+r["category"]+(" | Deadline: "+r["deadline"] if r["deadline"] else "")+(" | Review suspicious indicators" if r["suspicious"] else "")+f" | {len(r['attachments'])} attachment(s)")
            self.body.setPlainText(r["body"] or r["snippet"])
        self.update_controls()

    def update_controls(self):
        available=not self.busy and bool(self.account.currentText())
        self.refresh_button.setEnabled(available);self.next_button.setEnabled(available and bool(self.page))
        self.account.setEnabled(not self.busy);self.query.setEnabled(not self.busy)
        self.local_search.setEnabled(not self.busy);self.filter.setEnabled(not self.busy);self.list.setEnabled(not self.busy)
        self.ai_provider.setEnabled(not self.busy)
        for b in self.actions:b.setEnabled(available and self.selected() is not None)

    def start(self,kind,fn):
        if self.busy or self.closed:return
        self.busy=True;self.status.setText("Working: "+kind);self.update_controls()
        def work():
            try:data=fn();error=""
            except Exception as exc:
                data=None
                status=getattr(getattr(exc,"resp",None),"status",None) or getattr(exc,"status_code",None)
                error=("HTTP "+str(status)) if status else (str(exc) if isinstance(exc,(RuntimeError,ValueError)) else type(exc).__name__)
            if not self.closed:self.bus.result.emit(kind,data,error)
        threading.Thread(target=work,daemon=True).start()

    def refresh(self,*_):
        address=self.account.currentText();query=self.query.text().strip()
        if not address or self.busy:return
        self.start("refresh",lambda:(address,query,intel.list_messages(address,query)))

    def more(self,*_):
        if not self.page or self.busy:return
        address,query,token=self.loaded_account,self.loaded_query,self.page
        self.start("more",lambda:(address,query,intel.list_messages(address,query,page_token=token)))

    def live_changed(self,enabled):
        if enabled:
            self.seen.clear()
            self.tray.show();self.timer.start();self.poll()
        else:self.timer.stop();self.tray.hide()

    def poll(self):
        if not self.isVisible() or not self.live.isChecked() or self.busy:return
        address=self.account.currentText()
        if address:self.start("poll",lambda:(address,intel.list_messages(address,"in:inbox",limit=20)))

    def finished_work(self,kind,data,error):
        if self.closed:return
        self.busy=False;self.update_controls()
        if error:
            self.status.setText(kind+" failed: "+error+". Check Gmail authorization or API configuration.")
            return
        self.status.setText("Ready")
        if kind in ("refresh","more"):
            address,query,result=data
            if kind=="refresh":self.rows=[]
            known={r["id"] for r in self.rows}
            self.rows.extend(r for r in result["rows"] if r["id"] not in known)
            self.loaded_account=address;self.loaded_query=query;self.page=result["next"]
            self.render()
            self.status.setText(f"Loaded {len(self.rows)} messages. "+(f"{result['errors']} messages could not be retrieved. " if result["errors"] else "")+("More available." if self.page else "No more pages."))
        elif kind=="poll":
            address,result=data
            ids={r["id"] for r in result["rows"]}
            previous=self.seen.get(address)
            if previous is not None and self.live.isChecked() and self.isVisible():
                new=[r for r in result["rows"] if r["id"] not in previous and r["urgent"] and "UNREAD" in r["labels"]]
                if new:self.tray.showMessage("NOVA Email",f"{len(new)} new potentially important email(s). Open dashboard to review.",QSystemTrayIcon.MessageIcon.Information,8000)
            self.seen[address]=(previous or set())|ids
            self.status.setText("Live check complete. Refresh to update the displayed inbox.")
        elif kind in ("summary","reply","risk"):
            self.analysis.setPlainText(str(data))
            if kind=="reply" and self.isVisible():self.edit_reply(str(data))
        elif kind in ("archive","trash","read","star"):
            self.status.setText("Gmail change confirmed.")
            self.refresh()
        elif kind=="send":
            self.status.setText("Gmail confirmed the reply was sent." if data else "Gmail did not return a sent-message ID. Verify before retrying.")
        else:self.status.setText(str(data))

    def analyze(self,purpose):
        row=self.selected()
        if not row or self.busy:return
        provider=self.ai_provider.currentText()
        if QMessageBox.question(self,"Analyze email",f"Send this selected email's sender, subject, date and up to 14,000 characters of its text to {provider}? No attachments or other emails are sent. The AI cannot execute actions.")!=QMessageBox.StandardButton.Yes:return
        self.start(purpose,lambda:intel.ai_text(row,purpose,provider))

    def manual_reply(self):
        self.edit_reply("")

    def edit_reply(self,draft):
        row=self.selected()
        if not row or self.busy:return
        address=self.loaded_account
        body,ok=QInputDialog.getMultiLineText(self,"Review reply","Reply to: "+row["from"],draft)
        if not ok or not body.strip():return
        if QMessageBox.question(self,"Send reply","Send this reviewed reply from "+address+" to "+row["from"]+"?")!=QMessageBox.StandardButton.Yes:return
        self.start("send",lambda:mail.gmail_reply(address,row["id"],body.strip()))

    def modify(self,kind):
        r=self.selected()
        if not r or self.busy:return
        address=self.loaded_account;mid=r["id"]
        if kind in ("archive","trash"):
            if QMessageBox.question(self,"Confirm Gmail change",f"{'Archive' if kind=='archive' else 'Move to trash'} this email?\n{r['subject']}")!=QMessageBox.StandardButton.Yes:return
        if kind=="trash":fn=lambda:mail.gmail_trash(address,mid)
        elif kind=="archive":fn=lambda:mail.gmail_modify(address,mid,remove_labels=["INBOX"])
        elif kind=="read":fn=lambda:mail.gmail_modify(address,mid,remove_labels=["UNREAD"] if "UNREAD" in r["labels"] else [],add_labels=[] if "UNREAD" in r["labels"] else ["UNREAD"])
        else:fn=lambda:mail.gmail_modify(address,mid,remove_labels=["STARRED"] if "STARRED" in r["labels"] else [],add_labels=[] if "STARRED" in r["labels"] else ["STARRED"])
        self.start(kind,fn)

    def mark_read(self):self.modify("read")
    def star(self):self.modify("star")

    def follow(self):
        r=self.selected()
        if r:
            self.settings.setValue(self.key(r),not self.tracked(r));self.render()

    def history(self):
        r=self.selected()
        if not r:return
        try:self.query.setText(intel.sender_query(r));self.refresh()
        except ValueError as exc:self.status.setText(str(exc))

    def attachment(self):
        r=self.selected()
        if not r or not r["attachments"]:self.status.setText("No downloadable attachment in selected email.");return
        labels=[f"{i+1}. {a['name']} ({a['size']} bytes)" for i,a in enumerate(r["attachments"])]
        value,ok=QInputDialog.getItem(self,"Save attachment","Choose attachment:",labels,0,False)
        if not ok:return
        a=r["attachments"][labels.index(value)]
        filename=Path(a["name"].replace("\\","/")).name
        dest,_=QFileDialog.getSaveFileName(self,"Save attachment (not opened automatically)",str(Path.home()/"Downloads"/filename))
        if dest:
            address=self.loaded_account
            self.start("attachment",lambda:intel.download_attachment(address,r["id"],a["part"],dest))

    def reminder(self):
        r=self.selected()
        if not r:return
        from datetime import datetime
        value,ok=QInputDialog.getText(self,"Email reminder","Enter local date and time (YYYY-MM-DD HH:MM). Detected: "+(r["deadline"] or "none"))
        if not ok:return
        try:
            dt=datetime.strptime(value.strip(),"%Y-%m-%d %H:%M")
            if dt<=datetime.now():raise ValueError
        except ValueError:
            self.status.setText("Enter a valid future date and time.");return
        from actions.reminder import reminder
        self.start("reminder",lambda:reminder({"date":dt.strftime("%Y-%m-%d"),"time":dt.strftime("%H:%M"),"message":"Follow up on selected email"}))

    def hideEvent(self,event):
        self.live.setChecked(False)
        super().hideEvent(event)

    def shutdown(self):
        self.closed=True;self.timer.stop();self.tray.hide();self.hide()
