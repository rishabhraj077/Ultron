"""Windows login par auto-start (HKCU\\...\\Run). Admin rights ki zaroorat nahi."""
import os
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "UltronAI"
OLD_VALUE = "JarvisUltronAI"          # purane version ki entry (double start na ho)


def _command():
    if getattr(sys, "frozen", False):                      # PyInstaller EXE
        return f'"{sys.executable}" --autostart'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")   # console window ke bina
    if os.path.exists(pyw):
        exe = pyw
    main = os.path.abspath(sys.argv[0])
    return f'"{exe}" "{main}" --autostart'


def is_enabled():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, VALUE)
            return True
    except Exception:
        return False


def set_enabled(on):
    """True = login par start. Returns True agar operation successful."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            try:
                winreg.DeleteValue(k, OLD_VALUE)
            except FileNotFoundError:
                pass
            if on:
                winreg.SetValueEx(k, VALUE, 0, winreg.REG_SZ, _command())
            else:
                try:
                    winreg.DeleteValue(k, VALUE)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False
