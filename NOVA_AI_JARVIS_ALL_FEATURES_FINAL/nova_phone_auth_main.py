"""Launch NOVA with a browser-based Firebase account verification entry point."""
import webbrowser
from PyQt6.QtWidgets import QPushButton,QToolBar
import nova_phone_main as phone

class AuthNova(phone.PhoneNova):
    def __init__(self,orchestrator):
        super().__init__(orchestrator)
        bar=QToolBar("Account verification",self)
        self.addToolBar(bar)
        button=QPushButton("VERIFY MOBILE NUMBER")
        button.clicked.connect(self.verify_number)
        bar.addWidget(button)

    def verify_number(self):
        webbrowser.open("https://nova-phone-connect.web.app/")
        self.add_message("NOVA","Complete number verification in your browser. Account verification does not pair a phone; existing Android authorization remains required.")

if __name__=="__main__":
    phone.main.NovaWindow=AuthNova
    raise SystemExit(phone.main.main())
