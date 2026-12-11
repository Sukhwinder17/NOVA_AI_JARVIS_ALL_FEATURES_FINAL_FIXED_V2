"""Local telemetry and handcrafted navigation glyphs. No network or external assets."""
from collections import deque
from datetime import datetime
from pathlib import Path
from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap, QIcon, QPolygonF
from PyQt6.QtWidgets import QFrame, QLabel, QVBoxLayout, QHBoxLayout, QProgressBar, QWidget

GLYPHS={
 "assistant":[[(3,5),(17,5),(17,15),(10,15),(6,19),(6,15),(3,15),(3,5)],[(7,10),(13,10)]],
 "phone":[[(6,2),(14,2),(14,18),(6,18),(6,2)],[(9,15),(11,15)]],
 "inbox":[[(2,5),(18,5),(18,16),(2,16),(2,5)],[(2,5),(10,11),(18,5)]],
 "files":[[(2,6),(7,6),(9,8),(18,8),(18,16),(2,16),(2,6)]],
 "vision":[[(2,7),(2,3),(6,3)],[(14,3),(18,3),(18,7)],[(2,13),(2,17),(6,17)],[(14,17),(18,17),(18,13)],[(5,10),(10,6),(15,10),(10,14),(5,10)]],
 "messages":[[(3,4),(17,4),(17,14),(9,14),(5,18),(5,14),(3,14),(3,4)],[(6,8),(14,8)],[(6,11),(11,11)]],
 "system":[[(2,3),(18,3),(18,14),(2,14),(2,3)],[(10,14),(10,17)],[(6,17),(14,17)],[(5,9),(8,9),(10,6),(12,11),(15,9)]],
 "tools":[[(7,5),(3,10),(7,15)],[(13,5),(17,10),(13,15)],[(11,4),(9,16)]],
 "appearance":[[(10,2),(18,7),(18,13),(10,18),(2,13),(2,7),(10,2)],[(2,7),(10,12),(18,7)],[(10,12),(10,18)]],
}

def module_icon(key):
    pm=QPixmap(24,24)
    pm.fill(Qt.GlobalColor.transparent)
    p=QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(2,2)
    pen=QPen(QColor("#9ac8f4"),1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    for line in GLYPHS.get(key,[]):
        p.drawPolyline(QPolygonF([QPointF(x,y) for x,y in line]))
    p.end()
    return QIcon(pm)

class Trend(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.values=deque(maxlen=40)
        self.setMinimumHeight(72)
        self.setMaximumHeight(86)
    def add(self,value):
        self.values.append(value)
        self.update()
    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(self.rect()).adjusted(5,5,-5,-5)
        p.fillRect(r,QColor("#0c1522"))
        p.setPen(QPen(QColor("#20354c"),1))
        for i in range(5):
            y=r.top()+i*r.height()/4
            p.drawLine(QPointF(r.left(),y),QPointF(r.right(),y))
        for i in range(9):
            x=r.left()+i*r.width()/8
            p.drawLine(QPointF(x,r.top()),QPointF(x,r.bottom()))
        if len(self.values)>1:
            points=[QPointF(r.left()+(40-len(self.values)+i)*r.width()/39,r.bottom()-max(0,min(100,v))*r.height()/100) for i,v in enumerate(self.values)]
            p.setPen(QPen(QColor("#80c2ff"),1.7))
            p.drawPolyline(QPolygonF(points))
        p.end()

class TelemetryPanel(QFrame):
    clock_changed=pyqtSignal(str)
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setObjectName("telemetry")
        self.setFixedWidth(220)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(13,12,13,12)
        layout.setSpacing(8)
        title=QLabel("DEVICE / TELEMETRY")
        title.setObjectName("micro")
        layout.addWidget(title)
        self.metrics={}
        for name,caption in [("cpu","PROCESSOR"),("ram","MEMORY"),("disk","SYSTEM DISK")]:
            row=QHBoxLayout()
            label=QLabel(caption);label.setObjectName("metricCaption")
            row.addWidget(label)
            row.addStretch()
            value=QLabel("--%");value.setObjectName("metricValue")
            row.addWidget(value)
            layout.addLayout(row)
            bar=QProgressBar()
            bar.setRange(0,100)
            bar.setTextVisible(False)
            bar.setFixedHeight(7)
            layout.addWidget(bar)
            self.metrics[name]=(value,bar)
            if name=="cpu":
                self.trend=Trend()
                layout.addWidget(self.trend)
        self.battery=QLabel("POWER / --")
        self.battery.setObjectName("micro")
        layout.addWidget(self.battery)
        layout.addStretch()
        note=QLabel("LOCAL SENSORS\nRefresh / 2 seconds")
        note.setObjectName("micro")
        layout.addWidget(note)
        try:
            import psutil
            self.psutil=psutil
            self.psutil.cpu_percent(interval=None)
        except Exception:
            self.psutil=None
        self.timer=QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()
    def update_metric(self,key,value):
        label,bar=self.metrics[key]
        if value is None:
            label.setText("--%")
            bar.setValue(0)
            return
        label.setText(f"{value:.0f}%")
        bar.setValue(int(value))
    def refresh(self):
        self.clock_changed.emit(datetime.now().strftime("%H:%M:%S"))
        if self.psutil is None:
            return
        # Independent readings keep one unavailable sensor from breaking the rest.
        for key,read in [("cpu",lambda:self.psutil.cpu_percent(interval=None)),("ram",lambda:self.psutil.virtual_memory().percent),("disk",lambda:self.psutil.disk_usage(str(Path.home().anchor)).percent)]:
            try:
                value=read()
                self.update_metric(key,value)
                if key=="cpu":
                    self.trend.add(value)
            except Exception:
                self.update_metric(key,None)
        try:
            battery=self.psutil.sensors_battery()
            self.battery.setText(f"POWER / {battery.percent:.0f}%"+(" AC" if battery.power_plugged else "") if battery else "POWER / NOT REPORTED")
        except Exception:
            self.battery.setText("POWER / NOT REPORTED")
