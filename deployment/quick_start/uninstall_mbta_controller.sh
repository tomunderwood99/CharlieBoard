#!/bin/bash

###############################################################################
# CharlieBoard - Uninstall Script
#
# Reverses what setup_mbta_controller.sh installed:
#   - systemd services/timer (mbta_display, mbta_web, mbta_monitor, daily_reboot)
#   - the charlieboard service user, sudoers drop-in, and polkit rule
#   - /etc/profile.d/charlieboard.sh (charlieboard on PATH)
#   - a legacy /etc/profile.d/mbta_led_controller.sh, if an older install left one
#   - legacy aliases in ~/.bashrc
#   - the Python virtual environment
#   - (optional) .env configuration file and logs/ directory
#   - (optional) the headless WiFi helper's wifi_configurator.service
#
# It does NOT remove: the repository itself, apt packages, the system
# timezone, or the cloned headless_wifi_helper repo.
#
# Usage:
#   sudo ./deployment/quick_start/uninstall_mbta_controller.sh [options]
#
# Options:
#   -y, --yes        Do not prompt; remove everything except the WiFi helper
#                    service, .env and logs (use the flags below to add them).
#   --remove-config  Also delete the .env file.
#   --remove-logs    Also delete the logs/ directory.
#   --remove-wifi-helper
#                    Also disable/remove wifi_configurator.service.
#   -h, --help       Show this message and exit.
###############################################################################

set -u

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info()    { echo -e "${BLUE}ℹ${NC} $1"; }
log_success() { echo -e "${GREEN}✓${NC} $1"; }
log_warning() { echo -e "${YELLOW}⚠${NC} $1"; }
log_error()   { echo -e "${RED}✗${NC} $1"; }

ASSUME_YES=false
REMOVE_CONFIG=""
REMOVE_LOGS=""
REMOVE_WIFI_HELPER=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        -y|--yes) ASSUME_YES=true; shift ;;
        --remove-config) REMOVE_CONFIG=true; shift ;;
        --remove-logs) REMOVE_LOGS=true; shift ;;
        --remove-wifi-helper) REMOVE_WIFI_HELPER=true; shift ;;
        -h|--help)
            sed -n '3,30p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            log_error "Unknown argument: $1"
            echo "Run with --help to see available options." >&2
            exit 1
            ;;
    esac
done

if [ "$EUID" -ne 0 ]; then
    log_error "This script must be run as root (use sudo)"
    echo "Usage: sudo ./deployment/quick_start/uninstall_mbta_controller.sh"
    exit 1
fi

if [ ! -f "runtime/startup.py" ] || [ ! -f "pyproject.toml" ]; then
    log_error "Cannot find runtime/startup.py or pyproject.toml"
    log_error "Please run this script from the CharlieBoard repository root"
    exit 1
fi

PROJECT_DIR=$(pwd)
VENV_PATH="$PROJECT_DIR/venv"
ENV_FILE="$PROJECT_DIR/.env"
LOG_DIR="$PROJECT_DIR/logs"

ACTUAL_USER=${SUDO_USER:-$USER}
if [ "$ACTUAL_USER" = "root" ]; then
    ACTUAL_USER="pi"
fi
BASHRC_FILE="/home/$ACTUAL_USER/.bashrc"

# ask <var_name> <prompt> <default Y|N>: fills var with true/false unless preset.
ask() {
    local var="$1" prompt="$2" default="$3" reply
    if [ -n "${!var}" ]; then
        return
    fi
    if [ "$ASSUME_YES" = true ]; then
        printf -v "$var" '%s' false
        return
    fi
    if [ "$default" = "Y" ]; then
        read -p "$prompt [Y/n]: " reply
        reply=${reply:-Y}
    else
        read -p "$prompt [y/N]: " reply
        reply=${reply:-N}
    fi
    if [ "$reply" = "y" ] || [ "$reply" = "Y" ]; then
        printf -v "$var" '%s' true
    else
        printf -v "$var" '%s' false
    fi
}

echo ""
echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
echo -e "${BLUE}  CharlieBoard - Uninstall${NC}"
echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
echo ""
echo "Project directory: $PROJECT_DIR"
echo ""

if [ "$ASSUME_YES" != true ]; then
    read -p "This will remove CharlieBoard services and the virtual environment. Continue? [y/N]: " confirm
    if [ "${confirm:-N}" != "y" ] && [ "${confirm:-N}" != "Y" ]; then
        log_info "Aborted. Nothing was changed."
        exit 0
    fi
fi

ask REMOVE_CONFIG "Also delete the .env configuration file ($ENV_FILE)?" N
ask REMOVE_LOGS "Also delete the logs directory ($LOG_DIR)?" N
if [ -f /etc/systemd/system/wifi_configurator.service ]; then
    ask REMOVE_WIFI_HELPER "Also disable/remove the headless WiFi helper service (wifi_configurator.service)?" N
else
    REMOVE_WIFI_HELPER=false
fi

echo ""

# --- systemd services -------------------------------------------------------
log_info "Stopping and removing systemd services..."
for unit in mbta_display.service mbta_web.service mbta_monitor.service mbta_reboot_guard.service daily_reboot.timer daily_reboot.service; do
    systemctl stop "$unit" 2>/dev/null || true
    systemctl disable "$unit" 2>/dev/null || true
    rm -f "/etc/systemd/system/$unit"
done

if [ "$REMOVE_WIFI_HELPER" = true ]; then
    systemctl disable --now wifi_configurator.service 2>/dev/null || true
    rm -f /etc/systemd/system/wifi_configurator.service
    log_success "wifi_configurator.service removed (helper repo and its packages left in place)"
fi

rm -f /etc/sudoers.d/charlieboard
rm -f /etc/polkit-1/rules.d/49-charlieboard.rules
if id -u charlieboard >/dev/null 2>&1; then
    userdel charlieboard 2>/dev/null || true
fi
if getent group charlieboard >/dev/null; then
    groupdel charlieboard 2>/dev/null || true
fi

systemctl daemon-reload
systemctl reset-failed 2>/dev/null || true
log_success "Systemd units removed"

# --- PATH / shell config ----------------------------------------------------
for profile_d in /etc/profile.d/charlieboard.sh /etc/profile.d/mbta_led_controller.sh; do
    if [ -f "$profile_d" ]; then
        rm -f "$profile_d"
        log_success "Removed $profile_d"
    fi
done

if [ -f "$BASHRC_FILE" ]; then
    sed -i '/# MBTA LED Controller quick status command/d' "$BASHRC_FILE"
    sed -i '/alias display_status=/d' "$BASHRC_FILE"
    sed -i '/# MBTA LED Controller quick reboot command/d' "$BASHRC_FILE"
    sed -i '/alias display_reboot=/d' "$BASHRC_FILE"
    sed -i '/# MBTA LED Controller settings CLI/d' "$BASHRC_FILE"
    sed -i '/alias charlieboard=/d' "$BASHRC_FILE"
    log_success "Cleaned legacy aliases from $BASHRC_FILE"
fi

# --- files ------------------------------------------------------------------
if [ -d "$VENV_PATH" ]; then
    rm -rf "$VENV_PATH"
    log_success "Removed virtual environment"
fi

if [ "$REMOVE_CONFIG" = true ] && [ -f "$ENV_FILE" ]; then
    rm -f "$ENV_FILE"
    log_success "Removed $ENV_FILE"
fi

if [ "$REMOVE_LOGS" = true ] && [ -d "$LOG_DIR" ]; then
    rm -rf "$LOG_DIR"
    log_success "Removed $LOG_DIR"
fi

# Remove build artifacts from `pip install -e .`
rm -rf "$PROJECT_DIR"/*.egg-info

echo ""
log_success "CharlieBoard has been uninstalled."
echo ""
echo "Left in place (remove manually if desired):"
echo "  • The repository: $PROJECT_DIR   (rm -rf it when you're done)"
echo "  • apt packages installed by setup (python3-venv, libgpiod-dev, etc.)"
echo "  • The system timezone setting"
if [ "$REMOVE_WIFI_HELPER" != true ] && [ -f /etc/systemd/system/wifi_configurator.service ]; then
    echo "  • The headless WiFi helper (re-run with --remove-wifi-helper)"
fi
echo ""
