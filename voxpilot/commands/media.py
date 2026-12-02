"""Volume, media playback and screen brightness."""

from __future__ import annotations

import re
import time

from voxpilot.commands.base import Context, Registry
from voxpilot.platform_utils import IS_MAC, IS_WINDOWS, powershell, run, run_first, which
from voxpilot.textutils import parse_int

# Windows virtual-key codes
VK = {"volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF, "next": 0xB0,
      "previous": 0xB1, "stop": 0xB2, "play_pause": 0xB3}


def _press_vk(code: int, times: int = 1) -> bool:
    try:
        import ctypes  # noqa: PLC0415

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        for _ in range(times):
            user32.keybd_event(code, 0, 0, 0)
            user32.keybd_event(code, 0, 2, 0)  # KEYEVENTF_KEYUP
            time.sleep(0.01)
        return True
    except Exception:  # noqa: BLE001
        return False


def _amount(text: str | None, default: int = 10) -> int:
    if not text:
        return default
    value = parse_int(re.sub(r"\s*(?:percent|%|points?)$", "", text.strip()))
    return default if value is None else max(1, min(100, value))


# ----------------------------------------------------------------- volume
def _linux_volume(change: str) -> bool:
    """change is '+10', '-10', or '=50' (percent)."""
    sign, number = change[0], int(change[1:])
    if sign == "=":
        wp, pa, am = f"{number / 100:.2f}", f"{number}%", f"{number}%"
    else:
        sym = "+" if sign == "+" else "-"
        wp, pa, am = f"{number}%{sym}", f"{sym}{number}%", f"{number}%{sym}"
    return run_first([
        ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", wp],
        ["pactl", "set-sink-volume", "@DEFAULT_SINK@", pa],
        ["amixer", "-q", "-D", "pulse", "sset", "Master", am],
        ["amixer", "-q", "sset", "Master", am],
    ])


def _current_linux_volume() -> int | None:
    if which("wpctl"):
        code, out = run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], timeout=3)
        m = re.search(r"Volume:\s*([\d.]+)", out)
        if code == 0 and m:
            return int(round(float(m.group(1)) * 100))
    if which("pactl"):
        code, out = run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"], timeout=3)
        m = re.search(r"(\d+)%", out)
        if code == 0 and m:
            return int(m.group(1))
    return None


def _set_volume(change: str) -> bool:
    if IS_WINDOWS:
        sign, number = change[0], int(change[1:])
        steps = max(1, number // 2)  # each key press is 2%
        if sign == "=":
            return _press_vk(VK["volume_down"], 50) and (number == 0 or _press_vk(VK["volume_up"], steps))
        return _press_vk(VK["volume_up" if sign == "+" else "volume_down"], steps)
    if IS_MAC:
        sign, number = change[0], int(change[1:])
        expr = {"=": str(number), "+": f"(output volume of (get volume settings)) + {number}",
                "-": f"(output volume of (get volume settings)) - {number}"}[sign]
        return run_first([["osascript", "-e", f"set volume output volume ({expr})"]])
    return _linux_volume(change)


def volume_up(ctx: Context, amount: str | None = None) -> str | None:  # noqa: ARG001
    step = _amount(amount)
    if not _set_volume(f"+{step}"):
        return "I couldn't change the volume."
    return _volume_report()


def volume_down(ctx: Context, amount: str | None = None) -> str | None:  # noqa: ARG001
    step = _amount(amount)
    if not _set_volume(f"-{step}"):
        return "I couldn't change the volume."
    return _volume_report()


def set_volume(ctx: Context, level: str) -> str:  # noqa: ARG001
    text = re.sub(r"\s*(?:percent|%)$", "", level.strip())
    if text in ("max", "maximum", "full", "hundred"):
        value = 100
    elif text in ("min", "minimum", "zero", "nothing"):
        value = 0
    elif text == "half":
        value = 50
    else:
        value = parse_int(text)
    if value is None or not 0 <= value <= 100:
        return "Please tell me a volume between zero and one hundred percent."
    if not _set_volume(f"={value}"):
        return "I couldn't change the volume."
    return f"Volume set to {value} percent."


def _volume_report() -> str | None:
    if IS_WINDOWS or IS_MAC:
        return None
    level = _current_linux_volume()
    return f"Volume {level} percent." if level is not None else None


def mute(ctx: Context, action: str = "mute") -> str | None:  # noqa: ARG001
    if IS_WINDOWS:
        ok = _press_vk(VK["volume_mute"])
    elif IS_MAC:
        state = "true" if action == "mute" else "false"
        ok = run_first([["osascript", "-e", f"set volume output muted {state}"]])
    else:
        flag = {"mute": "1", "unmute": "0"}.get(action, "toggle")
        amixer_flag = {"mute": "mute", "unmute": "unmute"}.get(action, "toggle")
        ok = run_first([
            ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", flag],
            ["pactl", "set-sink-mute", "@DEFAULT_SINK@", flag],
            ["amixer", "-q", "-D", "pulse", "sset", "Master", amixer_flag],
            ["amixer", "-q", "sset", "Master", amixer_flag],
        ])
    return None if ok else "I couldn't change the sound."


# ------------------------------------------------------------------- media
def _media(action: str) -> bool:
    if IS_WINDOWS:
        return _press_vk(VK[action])
    if IS_MAC:
        return False
    playerctl = {"play_pause": "play-pause", "next": "next", "previous": "previous",
                 "stop": "stop", "play": "play", "pause": "pause"}[action]
    mpris = {"play_pause": "PlayPause", "next": "Next", "previous": "Previous", "stop": "Stop",
             "play": "Play", "pause": "Pause"}[action]
    if which("playerctl"):
        code, _ = run(["playerctl", playerctl], timeout=5)
        if code == 0:
            return True
    # Fallback: talk to the first MPRIS player over D-Bus directly.
    if which("dbus-send"):
        code, out = run(["dbus-send", "--session", "--dest=org.freedesktop.DBus",
                         "--type=method_call", "--print-reply", "/org/freedesktop/DBus",
                         "org.freedesktop.DBus.ListNames"], timeout=5)
        players = re.findall(r'"(org\.mpris\.MediaPlayer2\.[^"]+)"', out)
        if players:
            code, _ = run(["dbus-send", "--session", "--type=method_call",
                           f"--dest={players[0]}", "/org/mpris/MediaPlayer2",
                           f"org.mpris.MediaPlayer2.Player.{mpris}"], timeout=5)
            return code == 0
    return False


def _media_handler(action: str, reply: str | None = None):
    def handler(ctx: Context) -> str | None:  # noqa: ARG001
        if _media(action):
            return reply
        return "I couldn't find a media player that is playing."
    return handler


# -------------------------------------------------------------- brightness
def _brightness(change: str) -> bool:
    sign, number = change[0], int(change[1:])
    if IS_WINDOWS:
        if sign == "=":
            target = str(number)
        else:
            op = "+" if sign == "+" else "-"
            target = (f"[math]::Max(0,[math]::Min(100,(Get-CimInstance -Namespace root/WMI "
                      f"-ClassName WmiMonitorBrightness).CurrentBrightness {op} {number}))")
        script = (f"$v = {target}; (Get-CimInstance -Namespace root/WMI -ClassName "
                  "WmiMonitorBrightnessMethods) | Invoke-CimMethod -MethodName WmiSetBrightness "
                  "-Arguments @{Timeout=1; Brightness=[byte]$v} | Out-Null")
        return powershell(script)[0] == 0
    if IS_MAC:
        return False
    arg = f"{number}%" if sign == "=" else f"{number}%{sign}"
    return run_first([["brightnessctl", "-q", "set", arg],
                      ["light", "-S" if sign == "=" else ("-A" if sign == "+" else "-U"), str(number)]])


def brightness_up(ctx: Context, amount: str | None = None) -> str | None:  # noqa: ARG001
    return None if _brightness(f"+{_amount(amount)}") else _BRIGHTNESS_HELP


def brightness_down(ctx: Context, amount: str | None = None) -> str | None:  # noqa: ARG001
    return None if _brightness(f"-{_amount(amount)}") else _BRIGHTNESS_HELP


def set_brightness(ctx: Context, level: str) -> str:  # noqa: ARG001
    value = parse_int(re.sub(r"\s*(?:percent|%)$", "", level.strip()))
    if value is None or not 0 <= value <= 100:
        return "Please tell me a brightness between zero and one hundred percent."
    return f"Brightness set to {value} percent." if _brightness(f"={value}") else _BRIGHTNESS_HELP


_BRIGHTNESS_HELP = ("I couldn't change the brightness. On Linux, install brightnessctl; "
                    "external monitors may not support this.")


def register(reg: Registry) -> None:
    amount = r"(?: by (?P<amount>[a-z0-9 ]+?)(?: percent|%)?)?"
    reg.add("set_volume", [
        r"(?:set|change|put|turn) (?:the )?(?:volume|sound) (?:to|at) (?P<level>[a-z0-9 %]+)",
        r"volume (?:to |at )?(?P<level2>[a-z0-9 ]+?) ?(?:percent|%)",
    ], "Set the volume", ["set volume to 50 percent"], "Sound & media")(set_volume)
    reg.add("volume_up", [
        r"(?:turn|crank|bring) (?:the )?(?:volume|sound|it|music) up" + amount,
        r"(?:volume|sound) up" + amount,
        r"(?:increase|raise|boost) (?:the )?(?:volume|sound)" + amount,
        r"(?:turn (?:it )?|make it |a bit |little )?louder",
        r"turn up (?:the )?(?:volume|sound|music)" + amount,
    ], "Raise the volume", ["volume up", "increase volume by 20"], "Sound & media")(volume_up)
    reg.add("volume_down", [
        r"(?:turn|bring) (?:the )?(?:volume|sound|it|music) down" + amount,
        r"(?:volume|sound) down" + amount,
        r"(?:decrease|lower|reduce) (?:the )?(?:volume|sound)" + amount,
        r"(?:turn (?:it )?|make it |a bit |little )?(?:quieter|softer)",
        r"turn down (?:the )?(?:volume|sound|music)" + amount,
    ], "Lower the volume", ["volume down", "turn it down"], "Sound & media")(volume_down)
    reg.add("mute", [
        r"(?P<action>mute|unmute)(?: the)?(?: volume| sound| audio| computer| pc| speakers)?",
        r"(?:turn|switch) (?:the )?(?:sound|audio|volume) (?P<action2>off|on)",
    ], "Mute or unmute", ["mute", "unmute the sound"], "Sound & media")(
        lambda ctx, action="mute": mute(ctx, {"off": "mute", "on": "unmute"}.get(action, action)))

    media = r"(?: the)?(?: music| song| track| video| media| playback| player| spotify)"
    reg.add("media_pause", [
        r"(?:pause|stop)" + media + "?",
        r"(?:play|resume|continue|unpause)" + media + "?",
    ], "Play / pause media", ["pause the music", "resume"], "Sound & media")(
        _media_handler("play_pause"))
    reg.add("media_next", [
        r"(?:next|skip)(?: the)?(?: song| track| video| one)?",
        r"(?:play|go to) (?:the )?next(?: song| track| video| one)?",
        r"skip (?:this )?(?:song|track|video|one)",
    ], "Next track", ["next song", "skip"], "Sound & media")(_media_handler("next"))
    reg.add("media_previous", [
        r"(?:previous|last|go back to the (?:previous|last))(?: song| track| video| one)",
        r"previous",
        r"(?:play|go to) (?:the )?(?:previous|last)(?: song| track| video| one)?",
    ], "Previous track", ["previous song"], "Sound & media")(_media_handler("previous"))

    reg.add("set_brightness", [
        r"(?:set|change|put|turn) (?:the )?(?:screen )?brightness (?:to|at) (?P<level>[a-z0-9 %]+)",
    ], "Set screen brightness", ["set brightness to 70 percent"], "Sound & media")(set_brightness)
    reg.add("brightness_up", [
        r"(?:increase|raise|turn up) (?:the )?(?:screen )?brightness" + amount,
        r"(?:screen )?brightness up" + amount,
        r"(?:make (?:the |my )?screen )?brighter",
    ], "Brighter screen", ["brightness up"], "Sound & media")(brightness_up)
    reg.add("brightness_down", [
        r"(?:decrease|lower|reduce|turn down) (?:the )?(?:screen )?brightness" + amount,
        r"(?:screen )?brightness down" + amount,
        r"(?:make (?:the |my )?screen )?(?:dimmer|darker)|dim (?:the )?screen",
    ], "Dimmer screen", ["dim the screen"], "Sound & media")(brightness_down)
