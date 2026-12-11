import sys

from PyQt5.QtCore import Qt
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import QApplication

from core import config, startup
from core.voice import Assistant
from ui.hud import HUD

SINGLE_KEY = "UltronAI-single-instance"


def already_running(notify):
    """Doosra copy na khule (autostart + manual dono se). Manual click par pehle wale ka HUD dikha do."""
    s = QLocalSocket()
    s.connectToServer(SINGLE_KEY)
    if s.waitForConnected(300):
        if notify:
            s.write(b"show")
            s.flush()
            s.waitForBytesWritten(300)
        s.disconnectFromServer()
        return True
    return False


def main():
    boot = "--autostart" in sys.argv
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    if already_running(notify=not boot):
        return

    server = QLocalServer()
    QLocalServer.removeServer(SINGLE_KEY)
    server.listen(SINGLE_KEY)

    cfg = config.load()
    # self-heal: exe ki jagah badal jaye to bhi startup entry sahi ho jaati hai
    if cfg.get("autostart"):
        startup.set_enabled(True)

    assistant = Assistant(cfg, boot=boot)
    hud = HUD(cfg, assistant, boot=boot)

    def on_conn():
        c = server.nextPendingConnection()
        if c:
            c.close()
        hud.restore_hud()
    server.newConnection.connect(on_conn)

    hud.restore_hud()
    assistant.start()
    if not config.has_key(cfg):
        hud.open_menu(0)   # pehli baar: teen lines wala menu khud khulta hai -> API key daalo
    code = app.exec_()
    assistant.stop()
    sys.exit(code)


if __name__ == "__main__":
    main()
