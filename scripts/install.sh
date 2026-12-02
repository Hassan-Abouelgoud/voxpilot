#!/usr/bin/env bash
# VoxPilot installer for Linux (Debian/Ubuntu/Mint, Fedora/RHEL, Arch/Manjaro,
# openSUSE, Void, Solus, Gentoo) and macOS.
#
#   ./scripts/install.sh               install (asks for sudo to add system packages)
#   ./scripts/install.sh --no-system   skip system packages
#   ./scripts/install.sh --no-autostart  don't start VoxPilot automatically at login
#   ./scripts/install.sh --tray        add a pause/resume icon to the taskbar
#   ./scripts/install.sh --uninstall   remove VoxPilot (keeps your config and notes)
set -euo pipefail

APP_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/voxpilot"
VENV="$APP_HOME/venv"
BIN_DIR="$HOME/.local/bin"
DESKTOP_FILE="${XDG_DATA_HOME:-$HOME/.local/share}/applications/voxpilot.desktop"
REPO_URL="https://github.com/Hassan-Abouelgoud/voxpilot"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
info() { printf '  \033[36m·\033[0m %s\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }

uninstall() {
    bold "Removing VoxPilot"
    rm -f "$BIN_DIR/voxpilot" "$DESKTOP_FILE" "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/voxpilot.desktop"
    rm -rf "$VENV" "$APP_HOME/models"
    ok "Removed. Your settings remain in ${XDG_CONFIG_HOME:-$HOME/.config}/voxpilot (delete it if you like)."
    exit 0
}

install_system_packages() {
    local pkgs="" cmd=""
    if command -v apt-get >/dev/null 2>&1; then
        cmd="apt-get install -y"
        pkgs="python3 python3-venv python3-pip libportaudio2 espeak-ng playerctl libnotify-bin wl-clipboard xdotool"
        sudo apt-get update -qq || true
    elif command -v dnf >/dev/null 2>&1; then
        cmd="dnf install -y"
        pkgs="python3 python3-pip portaudio espeak-ng playerctl libnotify wl-clipboard xdotool"
    elif command -v pacman >/dev/null 2>&1; then
        cmd="pacman -S --needed --noconfirm"
        pkgs="python python-pip portaudio espeak-ng playerctl libnotify wl-clipboard xdotool"
    elif command -v zypper >/dev/null 2>&1; then
        cmd="zypper --non-interactive install"
        pkgs="python3 python3-pip portaudio espeak-ng playerctl libnotify-tools wl-clipboard xdotool"
    elif command -v xbps-install >/dev/null 2>&1; then
        cmd="xbps-install -y"
        pkgs="python3 portaudio espeak-ng playerctl libnotify wl-clipboard xdotool"
    elif command -v eopkg >/dev/null 2>&1; then
        cmd="eopkg install -y"
        pkgs="python3 portaudio espeak-ng playerctl libnotify wl-clipboard xdotool"
    elif command -v emerge >/dev/null 2>&1; then
        cmd="emerge --noreplace"
        pkgs="dev-lang/python media-libs/portaudio app-accessibility/espeak-ng media-sound/playerctl x11-libs/libnotify"
    elif command -v apk >/dev/null 2>&1; then
        die "Alpine (musl) is not supported: the Vosk speech engine only ships glibc builds."
    elif [[ "$(uname)" == "Darwin" ]]; then
        if command -v brew >/dev/null 2>&1; then
            info "Installing portaudio with Homebrew"
            brew install portaudio python3 || warn "brew install failed - continuing"
        else
            warn "Homebrew not found. Install portaudio yourself if the microphone doesn't work."
        fi
        return
    else
        warn "Unknown package manager. Please install: Python 3.9+, PortAudio, espeak-ng, playerctl."
        return
    fi
    info "Installing system packages (needs your password): $pkgs"
    # Install one by one so a single missing optional package doesn't stop everything.
    # shellcheck disable=SC2086
    if ! sudo $cmd $pkgs; then
        for p in $pkgs; do sudo $cmd "$p" >/dev/null 2>&1 || warn "Could not install $p (optional?)"; done
    fi
}

main() {
    local system=1 autostart=1 tray=0
    for arg in "$@"; do
        case "$arg" in
            --uninstall) uninstall ;;
            --no-system) system=0 ;;
            --no-autostart) autostart=0 ;;
            --tray) tray=1 ;;
            -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
            *) die "Unknown option: $arg" ;;
        esac
    done

    bold ""
    bold "  VoxPilot installer"
    bold ""
    [[ $EUID -eq 0 ]] && die "Please run this as your normal user, not root (it will ask for sudo when needed)."

    if [[ $system -eq 1 ]]; then install_system_packages; fi

    local py=""
    for candidate in python3 python; do
        if command -v "$candidate" >/dev/null 2>&1 && \
           "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; then
            py="$candidate"; break
        fi
    done
    [[ -n "$py" ]] || die "Python 3.9 or newer is required."
    ok "Using $($py --version)"

    # For the tray icon, reuse the distro's PySide6 if it is installed (saves a 100 MB download).
    local venv_flags="" system_qt=0
    if [[ $tray -eq 1 ]] && "$py" -c "import PySide6.QtWidgets" >/dev/null 2>&1; then
        venv_flags="--system-site-packages"; system_qt=1
    fi

    info "Creating a private Python environment in $VENV"
    mkdir -p "$APP_HOME"
    "$py" -m venv $venv_flags "$VENV" || die "Could not create a virtual environment (Debian/Ubuntu: sudo apt install python3-venv)."
    "$VENV/bin/python" -m pip install --quiet --upgrade pip

    info "Installing VoxPilot"
    if [[ -f "$PROJECT_DIR/pyproject.toml" ]]; then
        "$VENV/bin/python" -m pip install --quiet --upgrade "$PROJECT_DIR"
    else
        "$VENV/bin/python" -m pip install --quiet --upgrade "git+$REPO_URL"
    fi
    ok "VoxPilot installed"

    if [[ $tray -eq 1 ]]; then
        info "Setting up the taskbar icon (Qt)"
        if [[ $system_qt -eq 0 ]]; then
            "$VENV/bin/python" -m pip install --quiet PySide6-Essentials || warn "Could not install PySide6"
        fi
        "$VENV/bin/python" - <<'PY'
from voxpilot.config import Config
Config.load().persist("ui", "tray", True)
PY
        ok "Taskbar pause/resume icon enabled"
    fi

    mkdir -p "$BIN_DIR"
    ln -sf "$VENV/bin/voxpilot" "$BIN_DIR/voxpilot"
    ok "Command available: $BIN_DIR/voxpilot"
    case ":$PATH:" in
        *":$BIN_DIR:"*) ;;
        *) warn "$BIN_DIR is not on your PATH. Add this line to ~/.bashrc or ~/.zshrc:"
           printf '      export PATH="$HOME/.local/bin:$PATH"\n' ;;
    esac

    if [[ "$(uname)" != "Darwin" ]]; then
        mkdir -p "$(dirname "$DESKTOP_FILE")"
        cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=VoxPilot
GenericName=Voice Assistant
Comment=Control your computer with your voice
Exec=$VENV/bin/voxpilot
Icon=audio-input-microphone
Terminal=true
Categories=Utility;Accessibility;
Keywords=voice;assistant;speech;
EOF
        ok "Added VoxPilot to your applications menu"
    fi

    if [[ $autostart -eq 1 ]]; then
        "$VENV/bin/voxpilot" autostart on >/dev/null && ok "VoxPilot will start automatically when you log in"
    fi

    echo
    if [[ -t 0 ]]; then
        bold "  Let's set it up now."
        "$VENV/bin/voxpilot" setup || true
    else
        bold "  Done! Run 'voxpilot setup' to finish."
    fi
}

main "$@"
