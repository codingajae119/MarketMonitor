import sys
from pathlib import Path
from tempfile import gettempdir
from time import sleep

from PySide6.QtCore import QLockFile
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from . import config
from .app import Controller, icon


def main(name="MarketMonitor.local"):
    app = QApplication(sys.argv)
    app.setApplicationName("MarketMonitor")
    app.setWindowIcon(icon())
    app.setQuitOnLastWindowClosed(False)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    lock = QLockFile(str(Path(gettempdir()) / (name + ".lock")))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        for _ in range(20):
            client = QLocalSocket()
            client.connectToServer(name)
            if client.waitForConnected(100):
                client.disconnectFromServer()
                return 0
            sleep(0.05)
        QMessageBox.warning(None, "MarketMonitor", "실행 중인 앱과 연결할 수 없습니다.")
        return 1
    if not server.listen(name):
        QMessageBox.warning(None, "MarketMonitor", server.errorString())
        return 1
    config.log_error()
    try:
        s, items = config.load()
    except (ValueError, TypeError, OSError) as exc:
        config.log_error(exc)
        QMessageBox.critical(
            None,
            "설정을 열 수 없습니다",
            f"{config.PATH}\n{exc}\n파일을 확인한 뒤 다시 실행하세요.",
        )
        return 1
    controller = Controller(s, items)

    def show():
        while server.hasPendingConnections():
            server.nextPendingConnection().deleteLater()
        controller.visible()

    server.newConnection.connect(show)
    if server.hasPendingConnections():
        show()
    app.aboutToQuit.connect(controller.quit)
    result = app.exec()
    server.close()
    controller.pool.waitForDone()
    return result


if __name__ == "__main__":
    sys.exit(main())
