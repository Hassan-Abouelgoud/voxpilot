# Configuration

VoxPilot reads one YAML file. Find it with:

```bash
voxpilot config            # prints the path
voxpilot config --edit     # opens it in your editor
voxpilot config --reset    # restores the defaults
```

| OS      | Location                                          |
|---------|---------------------------------------------------|
| Linux   | `~/.config/voxpilot/config.yaml`                  |
| Windows | `%APPDATA%\VoxPilot\config.yaml`                  |
| macOS   | `~/Library/Application Support/VoxPilot/config.yaml` |

Restart VoxPilot after editing. Invalid values never crash VoxPilot: they are replaced
by the default, and `voxpilot doctor` shows a warning.

## `assistant`

| Key | Default | Meaning |
|-----|---------|---------|
| `name` | `Hassan` | The wake word. One or two words. You can also say *"change your name to Jarvis"*. |
| `wake_aliases` | `[]` | Other spellings the recognizer produces for the name. `voxpilot train-wake` fills this in. |
| `wake_sensitivity` | `0.8` | `0.5` (loose, more false triggers) to `1.0` (exact match only). |
| `require_wake_word` | `true` | `false` treats every sentence as a command (good for a quiet room). |
| `listen_timeout` | `8` | Seconds to wait for a command after hearing only the name. |
| `greeting` | `true` | Say hello on start. |
| `chime` | `true` | Short sounds when listening starts and stops. |
| `confirm_dangerous` | `true` | Ask before shutdown, restart, sleep and log out. |

## `stt` (speech recognition)

| Key | Default | Meaning |
|-----|---------|---------|
| `model` | `vosk-model-small-en-us-0.15` | A model name from <https://alphacephei.com/vosk/models> (downloaded automatically) or a path to an unpacked model folder. |
| `model_url` | `""` | Custom HTTPS download URL. |
| `device` | `null` | Microphone index or part of its name. `voxpilot mics` lists them. |
| `voice_gate` | `true` | Skip speech recognition while the room is quiet. This saves most of the CPU. Set it to `false` if a very quiet microphone isn't heard. |

**More accurate recognition:** use `vosk-model-en-us-0.22-lgraph` (128 MB download, about
300 MB RAM instead of about 100 MB).

## `tts` (voice)

| Key | Default | Meaning |
|-----|---------|---------|
| `enabled` | `true` | `false` = print replies only. |
| `engine` | `auto` | `espeak-ng`, `espeak`, `spd-say`, `pyttsx3`, `powershell`, `say` or `none`. |
| `rate` | `170` | Words per minute. |
| `voice` | `""` | Engine voice. espeak-ng: `en-us`, `en-gb+m3`, `en-us+f2` (`espeak-ng --voices`). Windows: e.g. `Microsoft Zira Desktop`. |
| `volume` | `1.0` | `0.0` to `1.0`. |

## `ui`

| Key | Default | Meaning |
|-----|---------|---------|
| `tray` | `false` | Show a microphone icon in the taskbar (system tray). **Click** it to pause or resume listening; **right-click** it for *Pause/Resume* and *Quit*. While paused, the microphone is fully released. |

The tray needs one extra library in VoxPilot's environment:

```bash
# Linux (KDE, GNOME, Wayland or X11) and Windows - native look:
~/.local/share/voxpilot/venv/bin/pip install PySide6-Essentials
# Lighter alternative for Windows / macOS / X11:
~/.local/share/voxpilot/venv/bin/pip install pystray Pillow
```

Or pass `--tray` to `scripts/install.sh` (`-Tray` for `install.ps1`). The installer does
both steps for you.

You can also pause from the terminal or a keyboard shortcut: `voxpilot pause`,
`voxpilot resume`, `voxpilot toggle`. On KDE, bind `voxpilot toggle` under
**System Settings → Shortcuts → Add Command**.

## `ai` (optional)

| Key | Default | Meaning |
|-----|---------|---------|
| `enabled` | `false` | Ask the AI when no built-in command matches. |
| `provider` | `ollama` | `ollama` (local and free) or `claude` (Anthropic API). |
| `model` | `""` | Empty = `llama3.2:3b` for Ollama, `claude-opus-5-5` for Claude. |
| `ollama_url` | `http://localhost:11434` | Where Ollama listens. |
| `api_key_env` | `ANTHROPIC_API_KEY` | Environment variable that holds your Claude key. The key is never stored in the config file. |
| `allow_commands` | `true` | Let the AI suggest a shell command. **You are always asked before it runs**, and destructive commands (`rm -rf /`, `mkfs`, `format C:`, ...) are always refused. |
| `timeout` | `60` | Seconds to wait for an answer. |

With the Claude provider, VoxPilot uses low effort for quick spoken answers. On models
that support it, VoxPilot also turns on Anthropic's server-side fallback, so a declined
request is retried on a fallback model.

## `apps` and `websites`

Give programs and sites your own names:

```yaml
apps:
  editor: code
  music: spotify
  my project: dolphin ~/Projects/Voiceie

websites:
  university: https://www.example.edu
  portfolio: https://github.com/your-name
```

*"Hassan, open editor"* runs `code`, and *"Hassan, open university"* opens the website.

## `custom_commands`

```yaml
custom_commands:
  - phrases: ["start work", "work mode"]       # any of these triggers it
    say: "Starting your work setup"            # optional reply
    open: ["https://github.com", "~/Projects"] # URLs, files or folders
    run: ["code"]                              # programs / shell commands

  - phrases: ["search my files for {query}"]   # {name} captures spoken words
    run: ["dolphin --select ~/{query}"]        # captured text is safely quoted

  - phrases: ["update my system"]
    run: ["konsole -e sudo apt update"]
    confirm: true                              # ask "Should I ...?" first
```

Custom commands are checked **before** built-in ones, so you can also override built-ins.
Placeholders must be lower-case (`{query}`, `{name}`).

## Other

| Key | Default | Meaning |
|-----|---------|---------|
| `weather.city` | `""` | Default city for weather. Empty = detect from your IP. |
| `notes_file` | `""` | Where notes go. Empty = `~/Documents/VoxPilot-notes.md`. |
