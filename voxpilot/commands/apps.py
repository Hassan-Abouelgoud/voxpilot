"""Opening and closing applications, folders and websites."""

from __future__ import annotations

import logging
import os
import re
import shlex
import time
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from voxpilot.commands.base import Context, Registry
from voxpilot.platform_utils import (
    IS_LINUX,
    IS_MAC,
    IS_WINDOWS,
    open_target,
    spawn,
    split_command,
    user_folder,
    which,
)

log = logging.getLogger(__name__)

BUILTIN_SITES = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "google mail": "https://mail.google.com",
    "google drive": "https://drive.google.com",
    "google maps": "https://maps.google.com",
    "maps": "https://maps.google.com",
    "google translate": "https://translate.google.com",
    "translate": "https://translate.google.com",
    "github": "https://github.com",
    "gitlab": "https://gitlab.com",
    "stack overflow": "https://stackoverflow.com",
    "stackoverflow": "https://stackoverflow.com",
    "linkedin": "https://www.linkedin.com",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "twitter": "https://x.com",
    "reddit": "https://www.reddit.com",
    "wikipedia": "https://www.wikipedia.org",
    "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.com",
    "outlook": "https://outlook.live.com",
    "whatsapp": "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com",
    "chat gpt": "https://chatgpt.com",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "spotify web": "https://open.spotify.com",
}

_FOLDER_WORDS = {
    "home": "home", "download": "downloads", "downloads": "downloads",
    "document": "documents", "documents": "documents", "desktop": "desktop",
    "picture": "pictures", "pictures": "pictures", "photos": "pictures",
    "music": "music", "video": "videos", "videos": "videos", "movies": "videos",
}

# Processes VoxPilot must never close, whatever the user says.
PROTECTED_PROCESSES = {
    "systemd", "init", "kwin", "kwin_x11", "kwin_wayland", "plasmashell", "gnome-shell",
    "xorg", "xwayland", "pipewire", "pulseaudio", "wireplumber", "dbus-daemon", "sddm",
    "gdm", "lightdm", "login", "sshd", "explorer", "winlogon", "csrss", "lsass",
    "services", "svchost", "dwm", "smss", "wininit", "python", "python3", "pythonw",
    "voxpilot", "sudo", "bash", "zsh", "fish", "sh",
}


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+ ]", " ", text.lower())).strip()


# ------------------------------------------------------------------- app index
@dataclass
class AppEntry:
    name: str
    launch: list[str] | str            # argv (Linux/mac) or a path to open (Windows)
    keys: list[str] = field(default_factory=list)       # normalised names to match against
    process_names: list[str] = field(default_factory=list)
    terminal: bool = False


_FIELD_CODES = re.compile(r"%[fFuUdDnNickvm]")


def _parse_desktop_file(path: Path) -> AppEntry | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    values: dict[str, str] = {}
    in_entry = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_entry = line == "[Desktop Entry]"
            continue
        if in_entry and "=" in line and not line.startswith("#"):
            key, _, value = line.partition("=")
            values.setdefault(key.strip(), value.strip())
    if values.get("Type", "Application") != "Application":
        return None
    if values.get("NoDisplay", "").lower() == "true" or values.get("Hidden", "").lower() == "true":
        return None
    exec_line = values.get("Exec")
    name = values.get("Name")
    if not exec_line or not name:
        return None
    try_exec = values.get("TryExec")
    if try_exec and not (which(try_exec) or Path(try_exec).exists()):
        return None
    exec_line = _FIELD_CODES.sub("", exec_line).replace("%%", "%")
    try:
        argv = [a for a in shlex.split(exec_line) if a]
    except ValueError:
        return None
    if not argv:
        return None
    if argv[0] == "env":  # env VAR=1 program ...
        while len(argv) > 1 and (argv[1] == "env" or "=" in argv[1]):
            argv.pop(1)
        argv = argv[1:] if len(argv) > 1 else argv

    keys = [_norm(name)]
    generic = values.get("GenericName")
    if generic:
        keys.append(_norm(generic))
    stem = path.stem.split(".")[-1]  # org.kde.dolphin -> dolphin
    keys.append(_norm(stem))
    process_names = {Path(argv[0]).name.lower()}
    if Path(argv[0]).name in ("flatpak", "snap") or "flatpak" in argv[0]:
        process_names = {stem.lower()}
    keys.extend(_norm(p) for p in process_names)
    return AppEntry(
        name=name,
        launch=argv,
        keys=[k for k in dict.fromkeys(keys) if k],
        process_names=sorted(p for p in process_names if p),
        terminal=values.get("Terminal", "").lower() == "true",
    )


def _linux_app_dirs() -> list[Path]:
    dirs = []
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    for base in [data_home] + data_dirs.split(":"):
        if base:
            dirs.append(Path(base) / "applications")
    dirs += [
        Path("/var/lib/flatpak/exports/share/applications"),
        Path.home() / ".local/share/flatpak/exports/share/applications",
        Path("/var/lib/snapd/desktop/applications"),
    ]
    seen, result = set(), []
    for d in dirs:
        if d not in seen and d.is_dir():
            seen.add(d)
            result.append(d)
    return result


def _windows_start_menu_dirs() -> list[Path]:
    dirs = []
    for env in ("APPDATA", "PROGRAMDATA"):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    return [d for d in dirs if d.is_dir()]


class AppIndex:
    """Lazily built list of installed applications, refreshed when something isn't found."""

    REFRESH_SECONDS = 60

    def __init__(self) -> None:
        self._entries: list[AppEntry] = []
        self._built_at = 0.0

    def entries(self, refresh: bool = False) -> list[AppEntry]:
        stale = time.monotonic() - self._built_at > self.REFRESH_SECONDS
        if not self._entries or (refresh and stale):
            self._entries = self._build()
            self._built_at = time.monotonic()
        return self._entries

    def _build(self) -> list[AppEntry]:
        entries: dict[str, AppEntry] = {}
        if IS_LINUX:
            for directory in _linux_app_dirs():
                for path in directory.glob("*.desktop"):
                    if path.name in entries:  # user files shadow system files
                        continue
                    entry = _parse_desktop_file(path)
                    if entry:
                        entries[path.name] = entry
        elif IS_WINDOWS:
            for directory in _windows_start_menu_dirs():
                for path in list(directory.rglob("*.lnk")) + list(directory.rglob("*.url")):
                    stem = path.stem
                    low = stem.lower()
                    if "uninstall" in low or "readme" in low or "help" == low:
                        continue
                    entries.setdefault(low, AppEntry(stem, str(path), [_norm(stem)],
                                                     [_norm(stem).replace(" ", "")]))
        elif IS_MAC:
            for directory in (Path("/Applications"), Path.home() / "Applications",
                              Path("/System/Applications")):
                if directory.is_dir():
                    for path in directory.glob("*.app"):
                        entries.setdefault(path.stem.lower(), AppEntry(
                            path.stem, ["open", "-a", str(path)], [_norm(path.stem)],
                            [path.stem.lower()]))
        log.info("Indexed %d applications", len(entries))
        return list(entries.values())

    def find(self, spoken: str, threshold: float = 0.78) -> tuple[AppEntry | None, float]:
        query = _norm(spoken)
        if not query:
            return None, 0.0
        best: AppEntry | None = None
        best_score = 0.0
        for attempt in (False, True):
            for entry in self.entries(refresh=attempt):
                for i, key in enumerate(entry.keys):
                    score = _similarity(query, key)
                    if i > 0:
                        score -= 0.02  # prefer the real name over generic name / id
                    if score > best_score:
                        best, best_score = entry, score
            if best_score >= threshold:
                return best, best_score
        return (best, best_score) if best_score >= threshold else (None, best_score)


def _similarity(query: str, key: str) -> float:
    if query == key:
        return 1.0
    q = query.replace(" ", "").replace("ph", "f")
    k = key.replace(" ", "").replace("ph", "f")
    if q == k:
        return 0.98
    if len(q) >= 3 and k.startswith(q):
        return 0.9
    if f" {query} " in f" {key} " and len(query) >= 3:
        return 0.86
    return SequenceMatcher(None, q, k).ratio()


APP_INDEX = AppIndex()


# ----------------------------------------------------------------- launching
def _terminal_argv() -> list[str] | None:
    if IS_WINDOWS:
        return ["cmd", "/c", "start", "cmd"]
    for term, args in (("x-terminal-emulator", []), ("konsole", []), ("gnome-terminal", []),
                       ("kgx", []), ("xfce4-terminal", []), ("mate-terminal", []),
                       ("lxterminal", []), ("tilix", []), ("alacritty", []), ("kitty", []),
                       ("wezterm", []), ("foot", []), ("xterm", [])):
        if which(term):
            return [term] + args
    return None


def _launch_entry(entry: AppEntry) -> bool:
    if isinstance(entry.launch, str):
        return open_target(entry.launch)
    argv = list(entry.launch)
    if entry.terminal:
        term = _terminal_argv()
        if term:
            argv = term + (["--"] if Path(term[0]).name in ("gnome-terminal", "kgx") else ["-e"]) + argv
    return spawn(argv)


def _special_app(name: str) -> bool | None:
    """Apps with well-known names that differ per OS. Returns None if not special."""
    name = _norm(name)
    if name in ("browser", "web browser", "internet", "the internet"):
        return open_target("https://www.google.com")
    if name in ("file manager", "files", "file explorer", "explorer", "my files"):
        return open_target(str(Path.home()))
    if name in ("terminal", "command line", "console", "command prompt", "cmd", "shell"):
        argv = _terminal_argv()
        return spawn(argv) if argv else False
    if name in ("settings", "system settings", "control center", "preferences"):
        if IS_WINDOWS:
            return open_target("ms-settings:")
        if IS_MAC:
            return spawn(["open", "-b", "com.apple.systempreferences"])
        for exe in ("systemsettings", "systemsettings5", "gnome-control-center",
                    "xfce4-settings-manager", "cinnamon-settings", "mate-control-center",
                    "lxqt-config"):
            if which(exe):
                return spawn([exe])
        return False
    if IS_WINDOWS:
        windows_apps = {
            "calculator": "calc", "notepad": "notepad", "paint": "mspaint",
            "task manager": "taskmgr", "control panel": "control", "powershell": "powershell",
            "snipping tool": "snippingtool", "word": "winword", "excel": "excel",
            "powerpoint": "powerpnt",
        }
        if name in windows_apps:
            return spawn(f'start "" {windows_apps[name]}', shell=True)
    if name in ("task manager", "system monitor") and IS_LINUX:
        for exe in ("plasma-systemmonitor", "ksysguard", "gnome-system-monitor",
                    "xfce4-taskmanager", "mate-system-monitor"):
            if which(exe):
                return spawn([exe])
    return None


def open_app(ctx: Context, name: str) -> str:
    """Resolve a spoken app name and start it."""
    spoken = name.strip()
    key = _norm(spoken)
    if not key:
        return "Which app should I open?"
    user_apps = {_norm(k): v for k, v in (ctx.config.get("apps") or {}).items()}
    user_sites = {_norm(k): v for k, v in (ctx.config.get("websites") or {}).items()}

    if key in user_apps:
        target = str(user_apps[key])
        if target.startswith(("http://", "https://")) or Path(target).expanduser().exists():
            ok = open_target(str(Path(target).expanduser()) if not target.startswith("http") else target)
        else:
            ok = spawn(split_command(target), shell=IS_WINDOWS)
        if ok:
            return f"Opening {spoken}."
        return f"I couldn't start {spoken}. Check the apps section of your config."
    if key in user_sites:
        open_target(str(user_sites[key]))
        return f"Opening {spoken}."

    special = _special_app(key)
    if special is not None:
        return f"Opening {spoken}." if special else f"I couldn't find a program for {spoken}."

    entry, score = APP_INDEX.find(key)
    if entry and (score >= 0.98 or (score >= 0.86 and key not in BUILTIN_SITES)):
        return f"Opening {entry.name}." if _launch_entry(entry) else f"I couldn't start {entry.name}."
    if key in BUILTIN_SITES:
        open_target(BUILTIN_SITES[key])
        return f"Opening {spoken}."
    if entry:
        return f"Opening {entry.name}." if _launch_entry(entry) else f"I couldn't start {entry.name}."
    exe = which(key.replace(" ", "-")) or which(key.replace(" ", ""))
    if exe:
        return f"Opening {spoken}." if spawn([exe]) else f"I couldn't start {spoken}."
    return f"I couldn't find an app called {spoken}."


def close_app(ctx: Context, name: str) -> str:  # noqa: ARG001 - signature shared by handlers
    try:
        import psutil  # noqa: PLC0415
    except ImportError:
        return "Closing apps needs the psutil package."
    key = _norm(name)
    if not key:
        return "Which app should I close?"
    candidates = {key.replace(" ", ""), key.replace(" ", "-")}
    entry, score = APP_INDEX.find(key)
    if entry and score >= 0.86:
        candidates.update(p.lower() for p in entry.process_names)
    candidates = {c for c in candidates if c and c not in PROTECTED_PROCESSES}
    if not candidates:
        return f"I won't close {name}, it is part of the system."

    try:
        me = psutil.Process().username()
    except Exception:  # noqa: BLE001
        me = None
    own_pid = os.getpid()
    victims = []
    for proc in psutil.process_iter(["pid", "name", "username"]):
        try:
            pname = (proc.info["name"] or "").lower()
            if pname.endswith(".exe"):
                pname = pname[:-4]
            if proc.info["pid"] == own_pid or pname in PROTECTED_PROCESSES:
                continue
            if me and proc.info["username"] and proc.info["username"] != me:
                continue
            if pname in candidates or any(len(c) >= 4 and pname.startswith(c) for c in candidates):
                victims.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    if not victims:
        return f"{name} doesn't seem to be running."
    for proc in victims:
        try:
            proc.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    _, alive = psutil.wait_procs(victims, timeout=3)
    for proc in alive:
        try:
            proc.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return f"Closed {name}."


def open_folder(ctx: Context, folder: str) -> str:  # noqa: ARG001
    word = folder.split(maxsplit=1)[0] if folder else "home"
    kind = _FOLDER_WORDS.get(word, word)
    path = user_folder(kind)
    if not path.exists():
        return f"I couldn't find your {kind} folder."
    return f"Opening your {kind} folder." if open_target(str(path)) else "I couldn't open the folder."


def open_website(ctx: Context, site: str) -> str:  # noqa: ARG001
    address = re.sub(r"\s*\bdot\b\s*", ".", site.strip()).replace(" ", "")
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?", address):
        return f"That doesn't look like a website address: {site}."
    open_target(f"https://{address}")
    return f"Opening {address}."


def register(reg: Registry) -> None:
    folders = "|".join(sorted(_FOLDER_WORDS, key=len, reverse=True))
    reg.add(
        "open_folder",
        rf"(?:open|show)(?: me)? (?:my |the )?(?P<folder>{folders})(?: folder| directory)?",
        "Open a common folder", ["open downloads", "open my documents folder"], "Apps & files",
    )(open_folder)
    reg.add(
        "open_website",
        [
            r"(?:open|go to|visit|browse to|navigate to) (?:the )?(?:website |site )?"
            r"(?P<site>[a-z0-9-]+(?:(?: dot |\.)[a-z0-9-]+)+(?:/\S*)?)",
        ],
        "Open a website by its address", ["go to github dot com", "open wikipedia.org"],
        "Web",
    )(open_website)
    reg.add(
        "open_app",
        r"(?:open|launch|start|run|load)(?: up)? (?:the |my )?(?:app |application |program )?"
        r"(?P<name>.+?)(?: app| application| program)?",
        "Open any installed app or known website",
        ["open firefox", "launch vs code", "open settings", "open youtube"], "Apps & files",
    )(open_app)
    reg.add(
        "close_app",
        r"(?:close|quit|exit|kill|terminate) (?:the |my )?(?:app |application |program )?"
        r"(?P<name>.+?)(?: app| application| program| window)?",
        "Close a running app", ["close firefox", "quit spotify"], "Apps & files",
    )(close_app)
