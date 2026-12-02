# Changelog

## 1.0.0 - 2026-12-02

First release.

- Offline speech recognition with Vosk (model downloads automatically on first run)
- Customisable wake word (default "Hassan"): a grammar-based name spotter runs alongside
  the main recogniser, plus fuzzy text matching and `voxpilot train-wake`
- Voice gate: about 0% CPU while the room is quiet. About 200 MB of RAM in total
- Safe near-miss matching for simple commands ("tell be a joke"); never for power commands
- Resumable speech-model download that survives slow or flaky connections
- 50+ built-in commands: apps, folders, websites, search, volume, media, brightness,
  timers, reminders, notes, typing, calculator, weather, screenshots, lock and power
- Custom voice commands with `{placeholders}` in YAML
- Optional AI brain: Ollama (local) or Claude, with confirmation before any command
  runs and a blocklist for destructive commands
- Linux (any glibc distro, X11 and Wayland), Windows 10/11 and macOS
- Guided setup, `voxpilot doctor` health check, keyboard (`--text`) mode
- Start at login on Linux, Windows and macOS (enabled by the installers), waiting for the
  sound system to be ready
- Optional taskbar (tray) icon to pause and resume listening, plus `voxpilot pause`,
  `resume` and `toggle`. While paused, the microphone is fully released
- `requirements.txt`, and a step-by-step install guide for every distro and Windows (docs/INSTALL.md)
