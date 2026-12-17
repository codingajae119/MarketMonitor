import shutil
import subprocess
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.sax.saxutils import escape

from .config import PRIORITIES, ROOT


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def post(settings, message):
    req = Request(
        "https://ntfy.sh/" + settings.topic,
        data=message.encode(),
        headers={
            "Priority": str(PRIORITIES.index(settings.priority) + 1),
            "Content-Type": "text/plain; charset=utf-8",
        },
    )
    with build_opener(NoRedirect).open(req, timeout=8) as response:
        if not 200 <= response.status < 300:
            raise OSError()
    return True


def sound():
    import winsound

    winsound.PlaySound("SystemNotification", winsound.SND_ALIAS | winsound.SND_ASYNC)


def toast(message):
    import winreg

    from winrt.windows.data.xml.dom import XmlDocument
    from winrt.windows.ui.notifications import (
        ToastNotification,
        ToastNotificationManager,
    )

    with winreg.CreateKey(
        winreg.HKEY_CURRENT_USER, r"Software\Classes\AppUserModelId\MarketMonitor"
    ) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "MarketMonitor")
    xml = XmlDocument()
    xml.load_xml(
        f'<toast><visual><binding template="ToastGeneric"><text>{escape(message)}</text></binding></visual><audio silent="true"/></toast>'
    )
    ToastNotificationManager.create_toast_notifier("MarketMonitor").show(
        ToastNotification(xml)
    )


def startup(enabled):
    import winreg

    path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        if enabled:
            uv = shutil.which("uv.exe") or shutil.which("uv")
            if not uv:
                raise FileNotFoundError("uv 실행 파일을 찾을 수 없습니다.")
            command = subprocess.list2cmdline(
                [uv, "run", "--directory", str(ROOT), "pythonw", "-m", "marketmonitor"]
            )
            winreg.SetValueEx(key, "MarketMonitor", 0, winreg.REG_SZ, command)
        else:
            try:
                value, _ = winreg.QueryValueEx(key, "MarketMonitor")
                if value.endswith("pythonw -m marketmonitor"):
                    winreg.DeleteValue(key, "MarketMonitor")
            except FileNotFoundError:
                pass
