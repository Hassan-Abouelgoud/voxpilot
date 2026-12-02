"""Taskbar (system tray) icon with Pause / Resume and Quit.

Backends, tried in order:

1. **Qt** (PySide6 or PyQt6): native StatusNotifierItem on KDE/GNOME (X11 and Wayland),
   and the notification area on Windows.
2. **pystray** + Pillow: lightweight fallback, best on Windows, macOS and X11.

The tray runs as its own small process, started by ``voxpilot run`` when ``ui.tray`` is
on. It talks to the assistant through :mod:`voxpilot.control`, and quits by itself when
the assistant stops.
"""

from __future__ import annotations

import logging
import threading
import time

from voxpilot import __app_name__, control, ui

log = logging.getLogger(__name__)

POLL_MS = 700
GREEN = (46, 160, 67)
GREY = (125, 125, 125)
RED = (220, 50, 47)


def _assistant_alive(pid: int | None) -> bool:
    if pid is None:
        return control.running_pid() is not None
    try:
        import psutil  # noqa: PLC0415

        return psutil.pid_exists(pid)
    except Exception:  # noqa: BLE001
        return True


def tooltip(paused: bool) -> str:
    if paused:
        return f"{__app_name__}: paused (click to resume)"
    return f"{__app_name__}: listening (click to pause)"


def toggle_label(paused: bool) -> str:
    return "Resume listening" if paused else "Pause listening"


# ------------------------------------------------------------------ Qt backend
def _load_qt():
    for name in ("PySide6", "PyQt6"):
        try:
            core = __import__(f"{name}.QtCore", fromlist=["QtCore"])
            gui = __import__(f"{name}.QtGui", fromlist=["QtGui"])
            widgets = __import__(f"{name}.QtWidgets", fromlist=["QtWidgets"])
            return core, gui, widgets
        except ImportError:
            continue
    return None


def _qt_icon(qt_gui, qt_core, paused: bool):
    """Theme icon when the desktop has one (looks native), otherwise a drawn icon."""
    names = (["microphone-sensitivity-muted", "audio-input-microphone-muted"] if paused
             else ["audio-input-microphone", "microphone-sensitivity-high"])
    for name in names:
        if qt_gui.QIcon.hasThemeIcon(name):
            return qt_gui.QIcon.fromTheme(name)
    pixmap = qt_gui.QPixmap(64, 64)
    pixmap.fill(qt_core.Qt.GlobalColor.transparent)
    p = qt_gui.QPainter(pixmap)
    p.setRenderHint(qt_gui.QPainter.RenderHint.Antialiasing)
    p.setPen(qt_core.Qt.PenStyle.NoPen)
    p.setBrush(qt_gui.QColor(*(GREY if paused else GREEN)))
    p.drawEllipse(2, 2, 60, 60)
    white = qt_gui.QColor(255, 255, 255)
    p.setBrush(white)
    p.drawRoundedRect(24, 12, 16, 26, 8, 8)            # microphone head
    pen = qt_gui.QPen(white, 4)
    p.setPen(pen)
    p.setBrush(qt_core.Qt.BrushStyle.NoBrush)
    p.drawArc(17, 20, 30, 26, 180 * 16, 180 * 16)      # holder
    p.drawLine(32, 46, 32, 53)                         # stand
    p.drawLine(24, 53, 40, 53)
    if paused:
        p.setPen(qt_gui.QPen(qt_gui.QColor(*RED), 6))
        p.drawLine(12, 52, 52, 12)
    p.end()
    return qt_gui.QIcon(pixmap)


def _run_qt(qt, pid: int | None) -> int:
    qt_core, qt_gui, qt_widgets = qt
    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([__app_name__])
    app.setApplicationName(__app_name__)
    app.setQuitOnLastWindowClosed(False)
    if not qt_widgets.QSystemTrayIcon.isSystemTrayAvailable():
        ui.error("Your desktop doesn't offer a system tray.")
        return 1

    icons = {False: _qt_icon(qt_gui, qt_core, False), True: _qt_icon(qt_gui, qt_core, True)}
    tray = qt_widgets.QSystemTrayIcon()
    menu = qt_widgets.QMenu()
    toggle_action = menu.addAction(toggle_label(False))
    menu.addSeparator()
    quit_action = menu.addAction(f"Quit {__app_name__}")
    tray.setContextMenu(menu)
    state = {"paused": None}

    def refresh() -> None:
        if not _assistant_alive(pid):
            tray.hide()
            app.quit()
            return
        paused = control.is_paused()
        if paused != state["paused"]:
            state["paused"] = paused
            tray.setIcon(icons[paused])
            tray.setToolTip(tooltip(paused))
            toggle_action.setText(toggle_label(paused))

    def toggle() -> None:
        control.toggle_paused()
        refresh()

    def quit_all() -> None:
        control.stop_assistant(pid)
        tray.hide()
        app.quit()

    def activated(reason) -> None:
        if reason == qt_widgets.QSystemTrayIcon.ActivationReason.Trigger:
            toggle()

    toggle_action.triggered.connect(toggle)
    quit_action.triggered.connect(quit_all)
    tray.activated.connect(activated)
    refresh()
    tray.show()
    timer = qt_core.QTimer()
    timer.timeout.connect(refresh)
    timer.start(POLL_MS)
    return int(app.exec() or 0)


# ------------------------------------------------------------- pystray backend
def _pil_icon(paused: bool):
    from PIL import Image, ImageDraw  # noqa: PLC0415

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=GREY if paused else GREEN)
    d.rounded_rectangle((24, 12, 40, 38), radius=8, fill="white")
    d.arc((17, 20, 47, 46), start=0, end=180, fill="white", width=4)
    d.line((32, 46, 32, 53), fill="white", width=4)
    d.line((24, 53, 40, 53), fill="white", width=4)
    if paused:
        d.line((12, 52, 52, 12), fill=RED, width=6)
    return img


def _run_pystray(pid: int | None) -> int:
    import pystray  # noqa: PLC0415

    images = {False: _pil_icon(False), True: _pil_icon(True)}
    stop = threading.Event()

    def on_toggle(icon, item) -> None:  # noqa: ARG001
        control.toggle_paused()
        sync(icon)

    def on_quit(icon, item) -> None:  # noqa: ARG001
        control.stop_assistant(pid)
        stop.set()
        icon.stop()

    def sync(icon) -> None:
        paused = control.is_paused()
        icon.icon = images[paused]
        icon.title = tooltip(paused)
        icon.update_menu()

    icon = pystray.Icon(
        "voxpilot", images[control.is_paused()], tooltip(control.is_paused()),
        menu=pystray.Menu(
            pystray.MenuItem(lambda _item: toggle_label(control.is_paused()), on_toggle, default=True),
            pystray.MenuItem(f"Quit {__app_name__}", on_quit),
        ),
    )

    def watcher() -> None:
        last = None
        while not stop.is_set():
            if not _assistant_alive(pid):
                icon.stop()
                return
            paused = control.is_paused()
            if paused != last:
                last = paused
                try:
                    sync(icon)
                except Exception:  # noqa: BLE001 - icon not ready yet
                    last = None
            time.sleep(POLL_MS / 1000)

    threading.Thread(target=watcher, daemon=True).start()
    icon.run()
    stop.set()
    return 0


# ---------------------------------------------------------------------- entry
def available_backend() -> str | None:
    if _load_qt() is not None:
        return "qt"
    try:
        import PIL  # noqa: F401, PLC0415
        import pystray  # noqa: F401, PLC0415

        return "pystray"
    except Exception:  # noqa: BLE001
        return None


def run_tray(pid: int | None = None) -> int:
    qt = _load_qt()
    if qt is not None:
        return _run_qt(qt, pid)
    try:
        return _run_pystray(pid)
    except ImportError:
        ui.error("The tray icon needs PySide6 (pip install PySide6-Essentials) "
                 "or pystray + Pillow (pip install pystray Pillow).")
        return 1
