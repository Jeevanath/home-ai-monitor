# Raspberry Pi telemetry monitor

## Pi health check

Install the read-only health utility:

```bash
sudo install -m 755 pi-health.sh /usr/local/bin/health-check
```

Run it anytime with:

```bash
health-check
```

It checks internet/DNS, gateway, CPU temperature, memory, root and attached
storage, USB devices, camera devices, Docker/Jellyfin, and selected services.

`new_telemetry.sh` runs on the remote Raspberry Pi. It controls the fan, reads
CPU temperature/load/uptime, refreshes weather data, and uploads one telemetry
record per minute to ThingSpeak.

## Install on the Raspberry Pi

Copy the script to the location expected by the service:

```bash
sudo mkdir -p /home/jeeva/scripts
sudo cp new_telemetry.sh /home/jeeva/scripts/
sudo chmod +x /home/jeeva/scripts/new_telemetry.sh
```

Install the required packages:

```bash
sudo apt install curl jq
```

Create the runtime environment file:

```bash
sudo install -m 600 home-ai-monitor.env.example /etc/home-ai-monitor.env
sudoedit /etc/home-ai-monitor.env
```

Set the real `WEATHER_API_KEY` and `THINGSPEAK_KEY` values in that file.

## Install and start the service

```bash
sudo cp systemd/home-ai-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now home-ai-monitor.service
```

Check status and logs:

```bash
systemctl status home-ai-monitor.service
journalctl -u home-ai-monitor.service -f
tail -f /home/jeeva/fan.log
```

The script uploads Raspberry Pi uptime in ThingSpeak field 8. An uptime reset
after a telemetry gap is useful evidence of a Pi reboot or power interruption.

## WiZ light control

WiZ bulbs support local JSON commands over UDP port 38899. Reserve a fixed LAN
IP for each bulb, copy `wiz_control.py` to `/home/jeeva/scripts/`, and create
the environment file:

```bash
sudo cp wiz.env.example /etc/wiz-control.env
sudoedit /etc/wiz-control.env
sudo cp systemd/wiz-control.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now wiz-control.service
```

The Pi service listens on port 8766. Set `WIZ_RPI_URL` in the dashboard
machine's `.env` to the Pi's Tailscale address, for example
`http://100.x.y.z:8766`, then open `/lights` in the dashboard.

The WiZ bulbs and Pi must be on the same LAN, and UDP port 38899 must not be
blocked between them.
