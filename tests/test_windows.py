import subprocess
import sys
from unittest.mock import patch
from uuid import uuid4

import pytest

from marketmonitor import notifications


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_startup():
    import winreg

    with (
        patch.object(winreg, "CreateKey"),
        patch.object(winreg, "SetValueEx") as write,
        patch.object(winreg, "QueryValueEx") as read,
        patch.object(winreg, "DeleteValue") as delete,
        patch("shutil.which", return_value=r"C:\My Apps\uv.exe"),
    ):
        notifications.startup(True)
        command = write.call_args.args[-1]
        assert command.startswith('"C:\\My Apps\\uv.exe" run') and command.endswith(
            "pythonw -m marketmonitor"
        )
        read.return_value = ("another command", 1)
        notifications.startup(False)
        delete.assert_not_called()
        read.return_value = (command, 1)
        notifications.startup(False)
        delete.assert_called_once()


def test_single_instance():
    # Separate Qt event loops and a unique endpoint keep this isolated from a live app.
    name = f"test-{uuid4().hex}"
    program = """
import subprocess,sys
from unittest.mock import patch
from marketmonitor.__main__ import main
from marketmonitor import config
from marketmonitor.app import Controller,QTimer
name=sys.argv[1]
original=Controller.__init__
def start(c,s,items):
 original(c,s,items)
 c.dialogs.clear()
 child=subprocess.Popen([sys.executable,'-c','from marketmonitor.__main__ import main; import sys; sys.exit(main(sys.argv[1]))',name])
 def check():
  if child.poll() is None or not c.widget.isVisible():
   QTimer.singleShot(50,check)
   return
  print('shown',child.returncode,flush=True)
  c.quit()
 QTimer.singleShot(50,check)
 QTimer.singleShot(8000,c.quit)
with patch.object(config,'load',return_value=(config.Settings(visible=False),[config.Item('A',enabled=False)])),patch.object(config,'save'),patch.object(config,'log_error'),patch.object(Controller,'__init__',start):
 sys.exit(main(name))
"""
    result = subprocess.run(
        [sys.executable, "-c", program, name],
        capture_output=True,
        timeout=15,
        check=True,
    )
    assert b"shown 0" in result.stdout
