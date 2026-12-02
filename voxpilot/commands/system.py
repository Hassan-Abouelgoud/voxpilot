"""System information and power control."""

from __future__ import annotations

import datetime as dt
import os
import socket
from pathlib import Path

from voxpilot.commands.base import Context, Registry
from voxpilot.platform_utils import (
    IS_LINUX,
    IS_MAC,
    IS_WINDOWS,
    desktop_environment,
    powershell,
    run_first,
    session_type,
    user_folder,
    which,
)
from voxpilot.textutils import humanize_duration

PC = r"(?: (?:the|my|this))?(?: computer| pc| system| laptop| machine| device)?"


def _ordinal(n: int) -> str:
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def tell_time(ctx: Context) -> str:  # noqa: ARG001
    now = dt.datetime.now()
    hour = now.hour % 12 or 12
    return f"It's {hour}:{now.minute:02d} {'AM' if now.hour < 12 else 'PM'}."


def tell_date(ctx: Context) -> str:  # noqa: ARG001
    now = dt.datetime.now()
    return f"Today is {now:%A}, {now:%B} {_ordinal(now.day)}, {now.year}."


def battery(ctx: Context) -> str:  # noqa: ARG001
    import psutil  # noqa: PLC0415

    try:
        info = psutil.sensors_battery()
    except Exception:  # noqa: BLE001
        info = None
    if info is None:
        return "I couldn't find a battery. This looks like a desktop computer."
    pct = int(round(info.percent))
    if info.power_plugged:
        return f"The battery is at {pct} percent and charging." if pct < 100 else "The battery is full."
    left = ""
    if info.secsleft not in (psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED) and info.secsleft > 0:
        left = f", about {humanize_duration(info.secsleft // 60 * 60)} left"
    return f"The battery is at {pct} percent{left}."


def system_status(ctx: Context) -> str:  # noqa: ARG001
    import psutil  # noqa: PLC0415

    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory()
    used_gb = (mem.total - mem.available) / 1024**3
    total_gb = mem.total / 1024**3
    disk_path = os.environ.get("SystemDrive", "C:") + "\\" if IS_WINDOWS else "/"
    try:
        disk = psutil.disk_usage(disk_path)
        disk_text = f" Your main disk is {disk.percent:.0f} percent full."
    except OSError:
        disk_text = ""
    uptime = int(dt.datetime.now().timestamp() - psutil.boot_time())
    return (
        f"CPU usage is {cpu:.0f} percent. You are using {used_gb:.1f} of {total_gb:.0f} "
        f"gigabytes of memory.{disk_text} The computer has been on for "
        f"{humanize_duration(uptime // 60 * 60)}."
    )


def ip_address(ctx: Context) -> str:  # noqa: ARG001
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is actually sent
            ip = s.getsockname()[0]
    except OSError:
        ip = "127.0.0.1"
    if ip.startswith("127."):
        return "You don't seem to be connected to a network."
    return f"Your local IP address is {ip.replace('.', ' dot ')}."


# ------------------------------------------------------------------- power
def _confirm(ctx: Context, question: str) -> bool:
    if not ctx.config.get("assistant.confirm_dangerous", True):
        return True
    return ctx.confirm(question)


def lock_screen(ctx: Context) -> str | None:  # noqa: ARG001
    if IS_WINDOWS:
        import ctypes  # noqa: PLC0415

        ok = bool(ctypes.windll.user32.LockWorkStation())  # type: ignore[attr-defined]
    elif IS_MAC:
        ok = run_first([["pmset", "displaysleepnow"]])
    else:
        ok = run_first([
            ["loginctl", "lock-session"],
            ["xdg-screensaver", "lock"],
            ["dbus-send", "--type=method_call", "--dest=org.freedesktop.ScreenSaver",
             "/org/freedesktop/ScreenSaver", "org.freedesktop.ScreenSaver.Lock"],
            ["gnome-screensaver-command", "-l"],
            ["xflock4"],
        ])
    return None if ok else "I couldn't lock the screen on this system."


def _power(ctx: Context, action: str) -> str | None:
    questions = {
        "shutdown": "Are you sure you want to shut down the computer?",
        "restart": "Are you sure you want to restart the computer?",
        "sleep": "Do you want me to put the computer to sleep?",
        "logout": "Are you sure you want to log out?",
    }
    if not _confirm(ctx, questions[action]):
        return "Okay, I won't."
    farewell = {"shutdown": "Shutting down. Goodbye!", "restart": "Restarting. See you soon!",
                "sleep": "Going to sleep.", "logout": "Logging out. Goodbye!"}[action]
    ctx.say(farewell)

    if IS_WINDOWS:
        commands = {
            "shutdown": [["shutdown", "/s", "/t", "0"]],
            "restart": [["shutdown", "/r", "/t", "0"]],
            "sleep": [["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]],
            "logout": [["shutdown", "/l"]],
        }[action]
    elif IS_MAC:
        osa = {"shutdown": "shut down", "restart": "restart", "sleep": "sleep", "logout": "log out"}
        commands = [["osascript", "-e", f'tell application "System Events" to {osa[action]}']]
    else:
        session = os.environ.get("XDG_SESSION_ID", "")
        commands = {
            "shutdown": [["systemctl", "poweroff"], ["loginctl", "poweroff"], ["shutdown", "-h", "now"]],
            "restart": [["systemctl", "reboot"], ["loginctl", "reboot"], ["shutdown", "-r", "now"]],
            "sleep": [["systemctl", "suspend"], ["loginctl", "suspend"]],
            "logout": [
                ["qdbus6", "org.kde.Shutdown", "/Shutdown", "logout"],
                ["qdbus", "org.kde.Shutdown", "/Shutdown", "logout"],
                ["gnome-session-quit", "--logout", "--no-prompt"],
                ["xfce4-session-logout", "--logout"],
                ["loginctl", "terminate-session", session] if session else [],
            ],
        }[action]
    if run_first(commands, timeout=20):
        if action in ("shutdown", "restart", "logout"):
            ctx.request_exit()
        return None
    return f"Sorry, I couldn't {action.replace('logout', 'log out')} the computer."


def screenshot(ctx: Context) -> str:  # noqa: ARG001
    folder = user_folder("pictures") / "Screenshots"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        folder = Path.home()
    path = folder / f"voxpilot-{dt.datetime.now():%Y%m%d-%H%M%S}.png"
    ok = False
    if IS_WINDOWS:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing;"
            "$b = [System.Windows.Forms.SystemInformation]::VirtualScreen;"
            "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height;"
            "$g = [System.Drawing.Graphics]::FromImage($bmp);"
            "$g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size);"
            f"$bmp.Save('{str(path).replace(chr(39), chr(39) * 2)}');"
        )
        ok = powershell(script)[0] == 0
    elif IS_MAC:
        ok = run_first([["screencapture", "-x", str(path)]])
    else:
        commands = [
            ["spectacle", "-b", "-n", "-f", "-o", str(path)],
            ["gnome-screenshot", "-f", str(path)],
            ["xfce4-screenshooter", "-f", "-s", str(path)],
            ["mate-screenshot", "-f", str(path)],
        ]
        if session_type() == "wayland":
            commands.append(["grim", str(path)])
        else:
            commands += [["scrot", str(path)], ["maim", str(path)],
                         ["import", "-window", "root", str(path)]]
        if desktop_environment() != "kde":
            commands.append(commands.pop(0))  # try spectacle last outside KDE
        ok = run_first(commands, timeout=20) and path.exists()
    if ok:
        return "Screenshot saved in your Pictures folder."
    return "I couldn't take a screenshot. Please install a screenshot tool such as spectacle or grim."


def register(reg: Registry) -> None:
    reg.add("time", [
        r"(?:what )?(?:is )?(?:the )?(?:current )?time(?: is it)?(?: now)?(?: please)?",
        r"what time is it(?: now)?", r"tell me the time",
    ], "Tell the time", ["what time is it"], "Information")(tell_time)
    reg.add("date", [
        r"(?:what )?(?:is )?(?:the |todays )?date(?: today| is it)?(?: today)?",
        r"what day is (?:it|today)(?: today)?", r"(?:what is )?todays date", r"tell me the date",
    ], "Tell the date", ["what's the date", "what day is it"], "Information")(tell_date)
    reg.add("battery", [
        r"(?:what is |how is )?(?:the |my )?battery(?: level| status| percentage| life)?",
        r"how much battery(?: do i have| is left| left)?(?: left)?",
    ], "Battery level", ["how much battery do I have"], "Information")(battery)
    reg.add("system_status", [
        r"(?:show |give me )?(?:the )?system (?:info|information|status|stats|usage)",
        r"how is (?:my |the )?(?:pc|computer|system|laptop)(?: doing)?",
        r"(?:what is (?:the |my )?)?(?:cpu|ram|memory)(?: usage| load)?",
    ], "CPU, memory, disk and uptime", ["system status", "how is my computer doing"],
       "Information")(system_status)
    reg.add("ip_address", [
        r"(?:what is )?(?:my |the )?(?:local )?ip(?: address)?",
    ], "Local IP address", ["what's my IP address"], "Information")(ip_address)
    reg.add("lock", [
        r"lock(?: the| my)? (?:screen|computer|pc|laptop|session|it)",
    ], "Lock the screen", ["lock the screen"], "Power")(lock_screen)
    reg.add("logout", [
        r"(?:log ?out|sign out|log off)(?: of)?(?: (?:my|the) (?:account|session|user))?" + PC,
    ], "Log out (asks first)", ["log out"], "Power")(lambda ctx: _power(ctx, "logout"))
    reg.add("shutdown", [
        r"(?:shut ?down|power off|power down)" + PC,
        r"(?:turn|switch) off (?:the |my |this )?(?:computer|pc|laptop|system|machine)",
        r"(?:turn|switch|shut) (?:the |my |this )?(?:computer|pc|laptop|system|machine) (?:off|down)",
    ], "Shut down (asks first)", ["shut down the computer"], "Power")(
        lambda ctx: _power(ctx, "shutdown"))
    reg.add("restart", [
        r"(?:restart|reboot)" + PC,
    ], "Restart (asks first)", ["restart the computer"], "Power")(lambda ctx: _power(ctx, "restart"))
    reg.add("sleep", [
        r"(?:put|send) (?:the |my |this )?(?:computer|pc|laptop|system|machine) to sleep",
        r"(?:suspend|hibernate)" + PC,
        r"sleep mode",
    ], "Sleep (asks first)", ["put the computer to sleep"], "Power")(lambda ctx: _power(ctx, "sleep"))
    reg.add("screenshot", [
        r"(?:take|grab|capture|make) (?:a )?screen ?shot(?: of (?:the |my )?screen)?",
        r"screen ?shot", r"capture (?:the |my )?screen",
    ], "Take a screenshot", ["take a screenshot"], "Apps & files")(screenshot)


__all__ = ["register", "IS_LINUX", "which"]
