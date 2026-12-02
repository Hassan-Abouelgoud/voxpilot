<div align="center">

# 🎙️ VoxPilot

**Pilot your computer with your voice.**
An offline, lightweight voice assistant for Linux and Windows. Say its name, then tell your PC what to do.

[![CI](https://github.com/Hassan-Abouelgoud/voxpilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Hassan-Abouelgoud/voxpilot/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20Windows%20%7C%20macOS-lightgrey)
![License](https://img.shields.io/badge/license-MIT-green)

*"Hassan, open Firefox."  ·  "Hassan, set a timer for ten minutes."  ·  "Hassan, volume fifty percent."*

</div>

---

## ✨ Features

- **🔒 Runs offline.** Speech recognition happens on your machine with [Vosk](https://alphacephei.com/vosk/). No audio ever leaves your PC.
- **🪶 Uses little memory.** About **200 MB of RAM** and **~0% CPU** while waiting for its name (a built-in voice gate skips recognition while the room is quiet).
- **🗣️ Your own wake word.** It's called *Hassan* by default. Rename it in the config, in setup, or by saying *"change your name to Jarvis"*. `voxpilot train-wake` teaches it your pronunciation.
- **⚡ 50+ built-in commands.** Apps, folders, websites, search, volume, media, brightness, timers, reminders, notes, typing, a calculator, weather, screenshots, lock, and power.
- **🧩 Your own commands.** Add phrases with `{placeholders}` in a simple YAML file, with no coding.
- **🧠 Optional AI brain.** Ask anything with a free local model ([Ollama](https://ollama.com)) or Claude. It can even suggest shell commands, but it **always asks you first** and refuses destructive ones.
- **🐧🪟 Cross-platform.** Any glibc Linux distro (Ubuntu, Kubuntu, Debian, Fedora, Arch, openSUSE, Mint, …) on X11 or Wayland. Windows 10/11. macOS (best effort).
- **⏸️ Pause button in the taskbar.** An optional tray icon: click to pause (the microphone is fully released), click again to resume. Also `voxpilot pause` / `resume` / `toggle` for keyboard shortcuts.
- **🩺 Friendly tooling.** Guided `setup`, a `doctor` health check that tells you how to fix each problem, autostart, and a keyboard mode for testing.

## 🎬 What you can say

Say the name, then the command, either together (*"Hassan, what time is it"*) or after the chime.

| Category | Examples |
|---|---|
| **Apps & files** | "open firefox" · "launch vs code" · "close spotify" · "open downloads" · "take a screenshot" |
| **Web** | "search for python tutorials" · "play lofi music on youtube" · "wikipedia alan turing" · "go to github dot com" · "what's the weather in cairo" |
| **Sound & media** | "volume up" · "set volume to 40 percent" · "mute" · "pause the music" · "next song" · "dim the screen" |
| **Productivity** | "set a timer for 5 minutes" · "remind me to stretch in 20 minutes" · "take a note buy milk" · "read my notes" · "type hello world" · "what is 25 times 4" |
| **Information** | "what time is it" · "what's the date" · "how much battery do I have" · "how is my computer doing" |
| **Power** *(asks first)* | "lock the screen" · "shut down the computer" · "restart" · "put the computer to sleep" · "log out" |
| **Assistant** | "what can you do" · "repeat that" · "change your name to Jarvis" · "goodbye" |
| **Anything else** | With the AI brain on: "explain recursion simply", "how much disk space is free?" |

Run `voxpilot commands` for the full list.

## 🚀 Installation

> 📘 **Full step-by-step guide for every Linux distro, Windows and macOS: [docs/INSTALL.md](docs/INSTALL.md)**

### Linux (any distro)

```bash
git clone https://github.com/Hassan-Abouelgoud/voxpilot.git
cd voxpilot
bash scripts/install.sh
```

The installer detects your package manager (apt, dnf, pacman, zypper, xbps, eopkg,
emerge) and installs PortAudio and espeak-ng. It then sets up VoxPilot in its own virtual
environment, adds `voxpilot` to `~/.local/bin` and your app menu, **turns on start-at-login**, and starts the setup wizard.

### Windows 10/11

1. Install [Python 3.9+](https://www.python.org/downloads/) and tick **"Add python.exe to PATH"**.
2. Download this repository (**Code → Download ZIP**) and unzip it.
3. In that folder, run in PowerShell:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\install.ps1
   ```

### Manual install (any OS)

```bash
pip install -r requirements.txt
pip install .            # or: pipx install .
voxpilot setup
voxpilot autostart on    # start automatically when you log in
```

On Linux you also need PortAudio (`libportaudio2` / `portaudio`) and preferably `espeak-ng`.

## 🏁 Quick start

```bash
voxpilot setup        # name, microphone, voice, wake-word training, AI, autostart
voxpilot              # start listening
voxpilot --text       # type instead of talking (great for testing)
voxpilot doctor       # check that everything works
```

| Command | What it does |
|---|---|
| `voxpilot` | Start the assistant |
| `voxpilot setup` | Guided setup |
| `voxpilot train-wake` | Teach it how you say its name |
| `voxpilot commands` | List everything you can say |
| `voxpilot mics` | List microphones |
| `voxpilot say hello` | Test the voice |
| `voxpilot doctor` | Diagnose problems |
| `voxpilot config [--edit\|--reset]` | Show, edit or reset the config |
| `voxpilot autostart on\|off` | Start at login |
| `voxpilot pause` / `resume` / `toggle` | Pause or resume listening |
| `voxpilot tray` | Show the taskbar pause icon (started automatically when `ui.tray: true`) |

## ⚙️ Customisation

Everything lives in one commented YAML file (`voxpilot config --edit`). A taste:

```yaml
assistant:
  name: Hassan            # your wake word

apps:
  editor: code            # "Hassan, open editor"

websites:
  university: https://www.example.edu

custom_commands:
  - phrases: ["start work", "work mode"]
    say: "Starting your work setup"
    open: ["https://github.com", "https://mail.google.com"]
    run: ["code"]
  - phrases: ["search my files for {query}"]
    run: ["dolphin --select ~/{query}"]
```

See **[docs/CONFIGURATION.md](docs/CONFIGURATION.md)** for every option.

### 🧠 Enabling the AI brain

**Ollama (free, private, offline):**

```bash
# install from https://ollama.com, then:
ollama pull llama3.2:3b
```

Then run `voxpilot setup` and choose option 1.

**Claude:** run `pip install anthropic` in VoxPilot's environment
(`~/.local/share/voxpilot/venv/bin/pip install anthropic`), set `ANTHROPIC_API_KEY`, and
choose option 2 in `voxpilot setup`.

## 🏗️ How it works

```mermaid
flowchart LR
    Mic[🎤 Microphone<br/>sounddevice] --> STT[Vosk<br/>offline speech-to-text]
    STT --> Wake{Wake word?<br/>fuzzy + trained aliases}
    Wake -- no --> STT
    Wake -- yes --> Norm[Normalise text]
    Norm --> Reg{Command registry<br/>custom → built-in}
    Reg -- match --> Act[Run handler<br/>apps · media · timers · ...]
    Reg -- no match --> AI[AI brain<br/>Ollama / Claude]
    AI -- command? --> Confirm[Ask yes/no<br/>+ blocklist]
    Act --> TTS[🔊 Text-to-speech<br/>espeak-ng · SAPI · say]
    AI --> TTS
    Confirm --> TTS
```

- **Audio** is read in 200 ms chunks into a *bounded* queue, so memory stays flat even if
  processing falls behind.
- **Wake-word matching** compares letters and sound-alike keys (*"has son"* ≈ *"Hassan"*),
  and only near the start of a sentence, which keeps false triggers rare.
- **While VoxPilot speaks,** the microphone buffer and recogniser are reset so it never
  reacts to its own voice.
- **Commands** are plain regular expressions over normalised text. The first match wins,
  and custom commands come first. The AI is only consulted when nothing matches.
- **Every OS action** goes through `platform_utils.py`, which tries the right tool for your
  system (e.g. `wpctl` → `pactl` → `amixer` for volume, or virtual keys on Windows) and
  degrades gracefully.

```
voxpilot/
├── cli.py            # command-line entry point (run, setup, doctor, ...)
├── assistant.py      # main loop: listen → wake word → dispatch → speak
├── audio.py          # microphone stream + chimes
├── stt.py            # Vosk model download/loading + recogniser
├── wakeword.py       # fuzzy wake-word detection
├── tts.py            # text-to-speech engine selection
├── ai.py             # optional Ollama / Claude brain + safety blocklist
├── config.py         # YAML config with validation + comment-preserving saves
├── platform_utils.py # cross-platform process/open/notify helpers
└── commands/         # built-in commands (apps, media, system, web, ...) + custom
```

## 🔐 Privacy & safety

- Speech recognition is **100% local**. VoxPilot never records or uploads audio.
- The network is used only when you ask for it: web searches open in your browser, the
  weather comes from wttr.in, the speech model is downloaded once, and the Claude provider
  is used only if you enable it.
- Transcripts are not written to the log unless you run with `--debug`.
- Shutdown, restart, sleep and log out always ask for confirmation. AI-suggested commands
  are shown, need a spoken "yes", and destructive patterns are blocked outright.

## 🛠️ Troubleshooting

| Problem | Fix |
|---|---|
| It doesn't react to its name | Run `voxpilot train-wake`, and check `voxpilot mics` and that the mic isn't muted. Try `wake_sensitivity: 0.7`. |
| `PortAudio is not installed` | `sudo apt install libportaudio2` (Debian/Ubuntu) or `portaudio` (Fedora/Arch/openSUSE) |
| No voice, only text | `sudo apt install espeak-ng` (or your distro's equivalent), then `voxpilot say hello` |
| "type …" doesn't type on Wayland | Install `wtype` or `ydotool`. Otherwise VoxPilot copies the text to the clipboard. |
| Media keys do nothing | Install `playerctl` |
| Anything else | `voxpilot doctor` and `voxpilot --debug` |

## 🧪 Development

```bash
pip install -e ".[dev]"
pytest              # ~250 tests: matching, parsing, config, AI safety, the full assistant loop
ruff check .
```

CI runs the test suite on Ubuntu, Windows and macOS with Python 3.9, 3.12 and 3.13.
See [CONTRIBUTING.md](CONTRIBUTING.md) to add your own commands.

## 🗺️ Roadmap

- [ ] More languages (Vosk has Arabic, French, German, Spanish, … models)
- [ ] Neural voices with Piper TTS
- [ ] Plugin system for third-party command packs

## 📄 License

[MIT](LICENSE) © 2026 Hassan
