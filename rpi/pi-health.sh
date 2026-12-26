#!/usr/bin/env bash
# Read-only Raspberry Pi health report. Run with: ./pi-health.sh
set -u

GREEN='\033[0;32m'; YELLOW='\033[0;33m'; RED='\033[0;31m'; RESET='\033[0m'
ok() { printf "%b[ OK ]%b %s\n" "$GREEN" "$RESET" "$*"; }
warn() { printf "%b[WARN]%b %s\n" "$YELLOW" "$RESET" "$*"; }
fail() { printf "%b[FAIL]%b %s\n" "$RED" "$RESET" "$*"; }
section() { printf '\n=== %s ===\n' "$*"; }

section "System"
printf 'Host: %s\nUptime: %s\n' "$(hostname)" "$(uptime -p 2>/dev/null || cat /proc/uptime)"
temp=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || true)
[ -n "$temp" ] && printf 'CPU temperature: %.1f°C\n' "$(awk "BEGIN {print $temp/1000}")"
free -h | awk 'NR==1 || NR==2 {print}'

section "Network and internet"
if ip route show default | grep -q .; then ok "Default gateway: $(ip route show default | head -1)"; else fail "No default gateway"; fi
if getent hosts google.com >/dev/null 2>&1; then ok "DNS resolution works"; else fail "DNS resolution failed"; fi
if curl -fsS --connect-timeout 5 --max-time 10 https://connectivitycheck.gstatic.com/generate_204 >/dev/null 2>&1; then ok "Internet HTTPS connectivity works"; else fail "Internet HTTPS connectivity failed"; fi

section "Storage"
df -hT / 2>/dev/null | awk 'NR==1 || NR==2 {print}'
lsblk -o NAME,MODEL,SIZE,FSTYPE,MOUNTPOINTS,TRAN 2>/dev/null || true

section "USB devices"
if command -v lsusb >/dev/null 2>&1; then
  usb=$(lsusb); [ -n "$usb" ] && { ok "USB devices detected"; printf '%s\n' "$usb"; } || warn "No USB devices detected"
else
  warn "lsusb is not installed (install usbutils)"
fi

section "Cameras"
cams=$(find /dev -maxdepth 1 -type c -name 'video*' -printf '%f\n' 2>/dev/null || true)
if [ -n "$cams" ]; then ok "Camera device(s): $cams"; else warn "No /dev/video camera detected"; fi

section "Docker and Jellyfin"
if command -v docker >/dev/null 2>&1; then
  if docker info >/dev/null 2>&1; then
    ok "Docker daemon is reachable"
    docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}' 2>/dev/null || true
    if docker inspect --format '{{.State.Status}}' jellyfin 2>/dev/null | grep -qx running; then ok "Jellyfin container is running"; else warn "Jellyfin container is not running or not found"; fi
  else fail "Docker is installed but not reachable (check docker group/daemon)"; fi
else warn "Docker is not installed"; fi
if curl -fsS --connect-timeout 3 --max-time 5 http://127.0.0.1:8096/health >/dev/null 2>&1; then ok "Jellyfin HTTP health is good"; else warn "Jellyfin HTTP health failed"; fi

section "Services"
for service in home-ai-dashboard home-ai-monitor docker; do
  if systemctl is-active --quiet "$service" 2>/dev/null; then ok "$service is active"; else warn "$service is not active or not installed"; fi
done
