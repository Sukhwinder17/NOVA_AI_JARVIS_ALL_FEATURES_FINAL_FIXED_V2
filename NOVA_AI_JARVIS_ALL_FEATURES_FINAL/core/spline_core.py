"""Optional visual-only React/Spline core, isolated from NOVA commands and data."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from PyQt6.QtCore import QUrl
from PyQt6.QtWidgets import QPushButton, QMessageBox

class StaticHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def list_directory(self, path):
        self.send_error(403)
        return None

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

class SplineCoreToggle:
    def __init__(self, owner, layout, robot):
        self.owner, self.layout, self.robot = owner, layout, robot
        self.button = QPushButton("TRY 3D CORE")
        self.button.setToolTip("Optional online interactive Spline scene; no email or assistant data is shared.")
        self.button.clicked.connect(self.toggle)
        self.view = None
        self.server = None
        self.profile = None
        self.guard = None
        self.page = None

    def toggle(self):
        if self.view is not None:
            self.restore()
            return
        dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
        if not (dist / "index.html").is_file():
            QMessageBox.information(self.owner, "3D Core", "Build the optional frontend first: open CMD in frontend, run npm install and npm run build. Then install PyQt6-WebEngine in NOVA's environment.")
            return
        try:
            from PyQt6.QtWebEngineWidgets import QWebEngineView
            from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor
        except ImportError:
            QMessageBox.information(self.owner, "3D Core", "Install the optional dependency: python -m pip install PyQt6-WebEngine. Restart NOVA.")
            return
        if QMessageBox.question(self.owner,"Enable online 3D core","Load the public Spline scene from its external server? Only the decorative scene is loaded. NOVA's files, Gmail and chat are not exposed.") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.server = ThreadingHTTPServer(("127.0.0.1",0),partial(StaticHandler,directory=str(dist)))
            self.server.daemon_threads = True
            Thread(target=self.server.serve_forever,daemon=True).start()
            port = self.server.server_address[1]
            origin = f"http://127.0.0.1:{port}/"
            class Guard(QWebEngineUrlRequestInterceptor):
                def interceptRequest(self, info):
                    url = info.requestUrl()
                    allowed = (url.scheme()=="http" and url.host()=="127.0.0.1" and url.port()==port) or (url.scheme()=="https" and (url.host()=="prod.spline.design" or url.host().endswith(".spline.design") or url.host()=="spline.design" or url.host()=="cdn.spline.design" or url.host()=="unpkg.com")) or url.scheme() in ("data","blob")
                    if not allowed:
                        info.block(True)
            class Page(QWebEnginePage):
                def acceptNavigationRequest(self, url, kind, is_main_frame):
                    return url.toString().startswith(origin) or (not is_main_frame and url.scheme() in ("data","blob"))
                def createWindow(self, kind):
                    return None
            self.view = QWebEngineView(self.owner)
            self.profile = QWebEngineProfile(self.view)
            self.guard = Guard(self.profile)
            self.profile.setUrlRequestInterceptor(self.guard)
            self.page = Page(self.profile,self.view)
            self.view.setPage(self.page)
            for attr in ("LocalContentCanAccessFileUrls","LocalContentCanAccessRemoteUrls","JavascriptCanOpenWindows","JavascriptCanAccessClipboard","PluginsEnabled"):
                value = getattr(QWebEngineSettings.WebAttribute, attr, None)
                if value is not None:
                    self.page.settings().setAttribute(value,False)
            self.profile.downloadRequested.connect(lambda download: download.cancel())
            self.view.setMinimumSize(320,300)
            self.layout.insertWidget(self.layout.indexOf(self.robot),self.view,1)
            self.robot.hide()
            self.robot.timer.stop()
            self.button.setText("RESTORE CLASSIC CORE")
            self.view.loadFinished.connect(self.loaded)
            self.view.load(QUrl(origin))
        except Exception as exc:
            self.restore()
            QMessageBox.warning(self.owner,"3D Core","Could not start 3D preview: "+str(exc))

    def loaded(self, ok):
        if not ok and self.view is not None:
            self.restore()
            QMessageBox.warning(self.owner,"3D Core","3D preview could not load. Classic core restored.")

    def restore(self):
        if self.view is not None:
            view = self.view
            self.view = None
            try:
                view.loadFinished.disconnect(self.loaded)
            except (TypeError, RuntimeError):
                pass
            view.stop()
            self.layout.removeWidget(view)
            view.hide()
            # Release page before its off-the-record profile.
            if self.page is not None:
                self.page.deleteLater()
            if self.profile is not None:
                self.profile.deleteLater()
            view.deleteLater()
        self.page = self.profile = self.guard = None
        if self.server is not None:
            server = self.server
            self.server = None
            Thread(target=self._stop_server,args=(server,),daemon=True).start()
        self.robot.show()
        self.robot.timer.start(33)
        self.button.setText("TRY 3D CORE")

    @staticmethod
    def _stop_server(server):
        server.shutdown()
        server.server_close()

    def shutdown(self):
        if self.view is not None or self.server is not None:
            self.restore()
