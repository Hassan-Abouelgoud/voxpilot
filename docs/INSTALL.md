# VoxPilot: step-by-step installation guide

This guide takes you from zero to "Hassan, what time is it?". By the end, VoxPilot
**starts automatically every time you turn on your computer**.

- [Linux: automatic installer (recommended)](#linux-automatic-installer-recommended)
- [Linux: manual install, per distribution](#linux-manual-install-per-distribution)
- [Windows 10 / 11](#windows-10--11)
- [macOS](#macos)
- [Start automatically when the computer starts](#start-automatically-when-the-computer-starts)
- [First run and setup wizard](#first-run-and-setup-wizard)
- [Updating and uninstalling](#updating-and-uninstalling)
- [Troubleshooting](#troubleshooting)

**What you need:** a microphone (a laptop's built-in one is fine), speakers or headphones,
Python 3.9 or newer, and an internet connection **once**, to download the 40 MB speech model.
After that, VoxPilot works fully offline.

---

## Linux: automatic installer (recommended)

This works on Ubuntu, Kubuntu, Xubuntu, Linux Mint, Pop!_OS, Debian, Fedora, RHEL,
Rocky, Alma, Arch, Manjaro, EndeavourOS, openSUSE, Void, Solus and Gentoo.

**Step 1: open a terminal.**
Press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>T</kbd>, or search for *Terminal* / *Konsole* in your app menu.

**Step 2: install git (if you don't have it).**

| Distribution | Command |
|---|---|
| Ubuntu / Kubuntu / Mint / Debian / Pop!_OS | `sudo apt install -y git` |
| Fedora / RHEL / Rocky / Alma | `sudo dnf install -y git` |
| Arch / Manjaro / EndeavourOS | `sudo pacman -S --needed git` |
| openSUSE | `sudo zypper install -y git` |

**Step 3: download VoxPilot.**

```bash
git clone https://github.com/Hassan-Abouelgoud/voxpilot.git
cd voxpilot
```

(No git? On GitHub click **Code → Download ZIP**, unzip it, and open a terminal in that folder.)

**Step 4: run the installer.**

```bash
bash scripts/install.sh
```

The installer:
1. detects your distribution and installs the system packages (it asks for your password once),
2. creates a private Python environment in `~/.local/share/voxpilot/venv`,
3. installs VoxPilot and adds the `voxpilot` command to `~/.local/bin`,
4. adds **VoxPilot** to your applications menu,
5. **turns on start-at-login**, and
6. starts the setup wizard ([see below](#first-run-and-setup-wizard)).

Installer options: `--tray` (adds a **pause/resume button to the taskbar**), `--no-system`
(skip system packages), `--no-autostart`, `--uninstall`.

**Step 5: if `voxpilot` is "command not found",** add `~/.local/bin` to your PATH, then open a new terminal:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
```

(Use `~/.zshrc` if you use zsh.)

That's it. Say **"Hassan, what can you do?"**

---

## Linux: manual install, per distribution

Use this if you prefer to do each step yourself.

**Step 1: install the system packages.** PortAudio is required (microphone). espeak-ng is
strongly recommended (voice). The rest are optional extras.

| Distribution | Command |
|---|---|
| **Ubuntu / Kubuntu / Mint / Debian / Pop!_OS** | `sudo apt install -y python3 python3-venv python3-pip libportaudio2 espeak-ng playerctl libnotify-bin wl-clipboard xdotool` |
| **Fedora / RHEL / Rocky / Alma** | `sudo dnf install -y python3 python3-pip portaudio espeak-ng playerctl libnotify wl-clipboard xdotool` |
| **Arch / Manjaro / EndeavourOS** | `sudo pacman -S --needed python python-pip portaudio espeak-ng playerctl libnotify wl-clipboard xdotool` |
| **openSUSE** | `sudo zypper install -y python3 python3-pip portaudio espeak-ng playerctl libnotify-tools wl-clipboard xdotool` |
| **Void** | `sudo xbps-install -y python3 portaudio espeak-ng playerctl libnotify wl-clipboard xdotool` |
| **Solus** | `sudo eopkg install -y python3 portaudio espeak-ng playerctl libnotify` |
| **Gentoo** | `sudo emerge media-libs/portaudio app-accessibility/espeak-ng media-sound/playerctl` |

Optional extras: `brightnessctl` (screen brightness), `wtype` or `ydotool` (typing text on Wayland).

> Alpine Linux and other musl-based distros are **not supported**: the Vosk speech engine
> only provides builds for glibc.

**Step 2: create a virtual environment and install.** Run this in the VoxPilot folder:

```bash
python3 -m venv ~/.local/share/voxpilot/venv
~/.local/share/voxpilot/venv/bin/pip install -r requirements.txt
~/.local/share/voxpilot/venv/bin/pip install .
mkdir -p ~/.local/bin
ln -sf ~/.local/share/voxpilot/venv/bin/voxpilot ~/.local/bin/voxpilot
```

**Step 3: check and set up.**

```bash
voxpilot doctor      # every line should be ✓ (or an optional !)
voxpilot setup       # name, microphone, voice, wake word, AI, autostart
```

**Step 4: turn on start-at-login.**

```bash
voxpilot autostart on
```

---

## Windows 10 / 11

**Step 1: install Python.**
1. Go to <https://www.python.org/downloads/> and download the latest Python 3.
2. Run the installer and **tick "Add python.exe to PATH"** at the bottom of the first screen.
3. Click **Install Now**.

**Step 2: download VoxPilot.**
On the GitHub page, click **Code → Download ZIP**, then right-click the ZIP and choose
**Extract All…** (for example into `Documents\voxpilot`).

**Step 3: open PowerShell in that folder.**
Open the extracted folder in File Explorer, click the address bar, type `powershell`,
and press <kbd>Enter</kbd>.

**Step 4: run the installer.**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
```

The installer creates a private Python environment in `%LOCALAPPDATA%\VoxPilot`, installs
VoxPilot, adds it to the **Start Menu** and your PATH, **turns on start-at-login**, and
opens the setup wizard.

Options: `-Tray` (adds a **pause/resume button to the taskbar**), `-NoAutostart`, `-Uninstall`.

**Step 5: allow the microphone.**
Go to **Settings → Privacy & security → Microphone** and turn on **"Let desktop apps access
your microphone"**.

Done! Open a **new** terminal (or use the Start Menu entry) and say **"Hassan, what time is it?"**

<details>
<summary>Manual install on Windows</summary>

```powershell
py -3 -m venv "$env:LOCALAPPDATA\VoxPilot\venv"
& "$env:LOCALAPPDATA\VoxPilot\venv\Scripts\pip" install -r requirements.txt
& "$env:LOCALAPPDATA\VoxPilot\venv\Scripts\pip" install .
& "$env:LOCALAPPDATA\VoxPilot\venv\Scripts\voxpilot" setup
& "$env:LOCALAPPDATA\VoxPilot\venv\Scripts\voxpilot" autostart on
```
</details>

---

## macOS

```bash
brew install portaudio python3
git clone https://github.com/Hassan-Abouelgoud/voxpilot.git && cd voxpilot
bash scripts/install.sh
```

Allow microphone access for your terminal app under **System Settings → Privacy & Security → Microphone**.
macOS support is best effort: media keys and brightness are not available.

---

## Start automatically when the computer starts

The installers turn this on for you. You can also control it any time:

```bash
voxpilot autostart on       # start at login
voxpilot autostart off      # stop starting at login
voxpilot autostart status   # enabled / disabled
```

How it works on each system:

| OS | What VoxPilot creates | Notes |
|---|---|---|
| Linux (KDE, GNOME, XFCE, Cinnamon, MATE, LXQt, …) | `~/.config/autostart/voxpilot.desktop` | The freedesktop.org autostart standard. On KDE, you'll also see it in **System Settings → Autostart**. |
| Windows | `VoxPilot.vbs` in your **Startup** folder (`shell:startup`) | Runs silently with no console window. Visible in **Task Manager → Startup apps**. |
| macOS | `~/Library/LaunchAgents/io.github.voxpilot.plist` | A standard launch agent. |

At login, VoxPilot runs in the background with no window. It waits up to 2 minutes for the
sound system to be ready, then greets you: *"Hi, I'm Hassan. Say my name when you need me."*
To stop it for the current session, say **"Hassan, goodbye"**.

### Pause button in the taskbar (optional)

With `ui.tray: true` (installer flag `--tray` / `-Tray`, or step 7 of `voxpilot setup`), a
microphone icon appears next to the clock:

- **Click it** to pause. The icon turns grey with a red line and the microphone is released.
- **Click it again** to resume.
- **Right-click it** for *Pause/Resume listening* and *Quit VoxPilot*.

From a terminal or a keyboard shortcut: `voxpilot pause`, `voxpilot resume`, `voxpilot toggle`.

---

## First run and setup wizard

`voxpilot setup` walks you through 8 short steps:

1. **Name:** what the assistant answers to (default *Hassan*).
2. **Microphone:** pick one from the list, or press Enter for the system default.
3. **Speech model:** downloads once (about 40 MB).
4. **Voice:** it says hello so you can check your speakers.
5. **Teach me my name:** say the name 4 times after the beep. This greatly improves
   wake-word accuracy, especially for names that aren't English words.
6. **AI brain (optional):** off, Ollama (free, local) or Claude (API key).
7. **Taskbar pause button:** show the tray icon (if a tray library is installed).
8. **Start automatically:** yes or no.

Then start it with `voxpilot` (or from your app menu) and talk:

> **"Hassan, open Firefox"** · **"Hassan, set a timer for 5 minutes"** · **"Hassan, volume up"**

You can say the name and the command in one breath, or say **"Hassan"**, wait for the chime,
then give the command.

---

## Updating and uninstalling

**Update:** download the new version (`git pull`, or a new ZIP), then run the installer
again. Your settings are kept.

**Uninstall:**

```bash
bash scripts/install.sh --uninstall                                          # Linux / macOS
```
```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1 -Uninstall      # Windows
```

Your settings stay in `~/.config/voxpilot` (Linux) or `%APPDATA%\VoxPilot` (Windows).
Delete that folder too if you want to remove everything.

---

## Troubleshooting

Start with:

```bash
voxpilot doctor          # checks everything and prints the exact fix
voxpilot --debug         # shows what the recognizer hears
```

| Problem | Solution |
|---|---|
| It doesn't react to its name | Run `voxpilot train-wake`, check `voxpilot mics`, make sure the mic isn't muted, and try `wake_sensitivity: 0.7` in the config |
| `PortAudio is not installed` | Install `libportaudio2` (Debian/Ubuntu) or `portaudio` (others) |
| No voice, replies are only printed | Install `espeak-ng`, then test with `voxpilot say hello` |
| `voxpilot: command not found` | Add `~/.local/bin` to PATH (Linux), or open a **new** terminal (Windows) |
| Doesn't start at login | Run `voxpilot autostart status`. Check the log at `~/.local/share/voxpilot/voxpilot.log` (Linux) or `%LOCALAPPDATA%\VoxPilot\voxpilot.log` (Windows) |
| "Already running" | Another copy is active (maybe the autostarted one). Say "Hassan, goodbye" to it first. |
| Speech model download fails | Download [vosk-model-small-en-us-0.15.zip](https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip) yourself and unzip it into `~/.local/share/voxpilot/models/` (Linux) or `%LOCALAPPDATA%\VoxPilot\models\` (Windows) |
| Windows: no microphone input | **Settings → Privacy & security → Microphone →** allow desktop apps |
