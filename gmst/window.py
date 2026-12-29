"""The app in a window of its own.

There is no server and no address here. The page is handed to the window as one piece of text, may not connect
to anything, and talks to the tool through one function inside this program.
"""

from __future__ import annotations

import os
import re
import secrets
import sys
import threading
import time

from . import paths as P
from . import scan as scanner
from . import work
from .server import UI, App, answer


def page() -> str:
    """The whole page as one text: the styles and the scripts are put inside it."""

    def read(name: str) -> str:
        return (UI / name).read_text("utf-8")

    inside: dict[str, str] = {}

    def without_imports(name: str) -> str:
        """A script that names what it needs, instead of loading it. What it needs goes in before it, whoever asks, so that none can be forgotten here."""

        def there(m: re.Match) -> str:
            if m[2] not in inside:
                code = without_imports(m[2])
                out = ", ".join(re.findall(r"^export (?:(?:async )?function|const) (\w+)", code, re.M))
                inside[m[2]] = (
                    f"const from_{m[2]} = (() => {{\n{re.sub(r'^export ', '', code, flags=re.M)}\nreturn {{ {out} }};\n}})();\n"
                )
            return f"const {{{m[1].replace(' as ', ': ')}}} = from_{m[2]};"

        return re.sub(r'^import \{([^}]+)\} from "\./(\w+)\.js";$', there, read(f"{name}.js"), flags=re.M)

    once = secrets.token_urlsafe(16)
    rules = f"default-src 'none'; script-src 'nonce-{once}' 'unsafe-eval'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'"
    app = without_imports("app")
    script = "window.inApp = true;\n" + "".join(inside.values()) + app
    html = read("index.html")
    for old, new in (
        ('<link rel="icon" href="icon.svg">', f'<meta http-equiv="Content-Security-Policy" content="{rules}">'),
        ('<link rel="stylesheet" href="app.css">', f"<style>{read('app.css')}</style>"),
        ('<script type="module" src="app.js"></script>', f'<script type="module" nonce="{once}">{script}</script>'),
    ):
        assert old in html
        html = html.replace(old, new)
    return html


class Bridge:
    """All that the page can reach."""

    def __init__(self, app: App):
        self._app, self._window = app, None

    def call(self, prefix: str, name: str, arg: dict) -> list:
        if prefix not in ("get", "post") or not isinstance(arg, dict):
            return [400, {"error": "That request makes no sense."}]
        if os.environ.pop("GMST_DRAWN", ""):  # for the check of the packed app: the page is there, and its scripts work
            work.save("drawn", f"{prefix} {name}")
        return list(answer(self._app, prefix, name, arg))

    def folder(self, start: str = "") -> str | None:
        """The system's own window to choose a folder."""
        import webview

        got = self._window.create_file_dialog(
            webview.FileDialog.FOLDER, directory=start if os.path.isdir(start) else ""
        )
        return got[0] if got else None


def can() -> bool:
    """Is there all that a window needs?"""
    try:
        import webview

        if P.WINDOWS:  # an old Windows may lack the part that draws the page
            from webview.platforms import winforms

            return winforms.is_chromium
        return bool(webview)
    except Exception:  # whatever is wrong with it, the browser works
        return False


def missing() -> bool:
    """Say what an older Windows lacks. True when that was said."""
    if not P.WINDOWS:
        return False
    import ctypes

    ctypes.windll.user32.MessageBoxW(
        None,
        "Windows needs one more part to show this app: the Microsoft Edge WebView2 Runtime. It is free, from Microsoft. "
        "Install it, then start the app again.",
        "GetMyShitTogether",
        0x40,
    )
    return True


def _dark() -> bool:
    if sys.platform == "darwin":
        import Foundation

        return Foundation.NSUserDefaults.standardUserDefaults().stringForKey_("AppleInterfaceStyle") == "Dark"
    if not P.WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        ) as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def _paint(window) -> None:
    """The bar at the top in the colour of the app. Windows 11 and a Mac can do that; an older Windows keeps its own."""
    if sys.platform == "darwin":  # a clear bar shows the colour of the window, and light text needs the dark look
        import AppKit

        window.native.setTitlebarAppearsTransparent_(True)
        bar = window.native.contentView().superview().subviews().lastObject()
        if bar.respondsToSelector_("setBackgroundColor:"):
            bar.setBackgroundColor_(AppKit.NSColor.clearColor())
    if P.WINDOWS:
        import ctypes

        dark = _dark()
        for what, colour in (
            (35, 0x0F1307 if dark else 0x384A0D),
            (36, 0xF3F7F1),
            (34, 0x0F1307 if dark else 0x384A0D),
        ):  # bar, text, edge
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(window.native.Handle.ToInt64()), what, ctypes.byref(ctypes.c_int(colour)), 4
            )


def _hurry(app: App, window) -> bool | None:
    """The person closes the window. A move first finishes the file it is at, so that nothing is left half done."""
    app.stop.set()
    if app.job["state"] != "running" or app.job["name"] not in ("apply", "undo"):
        return None
    if not app.closing:
        app.closing = True

        def wait():
            window.evaluate_js("closingSoon()")
            while app.job["state"] == "running":
                time.sleep(0.1)
            window.destroy()

        threading.Thread(target=wait, daemon=True).start()
    return False


def run(path: str | None = None) -> None:
    import webview

    app = App()
    if path:
        app.root = scanner.check_root(path)
    bridge = Bridge(app)
    screen = webview.screens[0]
    window = bridge._window = webview.create_window(
        "GetMyShitTogether",
        html=page(),
        js_api=bridge,
        width=min(1320, int(screen.width * 0.92)),
        height=min(860, int(screen.height * 0.9)),
        min_size=(720, 560),
        background_color="#07130f" if _dark() else "#0d4a38",
        text_select=True,
    )
    window.events.before_show += lambda: _paint(window)
    window.events.closing += lambda: _hurry(app, window)
    if port := os.environ.get("GMST_DEBUG_PORT"):  # for the tests that press the buttons of the real app
        webview.settings["REMOTE_DEBUGGING_PORT"] = int(port)
    # Not the private mode: that one deletes its own folder at the end, and this tool deletes nothing.
    webview.start(private_mode=False, storage_path=str(P.home() / "window"), gui="edgechromium" if P.WINDOWS else None)
