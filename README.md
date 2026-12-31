# 7Hills AI

Use Python 3.11+ and install dependencies with `python -m pip install -r requirements.txt`.
Set THINGSPEAK_CHANNEL_ID and, for a private channel, THINGSPEAK_READ_API_KEY
in .env. Start Ollama with the configured OLLAMA_MODEL available (default qwen3:4b).

Run from the project root.

- `python app.py` or `python -m scripts.monitor` syncs and prints a 24-hour AI report.
- `python -m scripts.test_history` syncs and prints the statistics without Ollama.
- `python -m pytest tests` runs the offline tests.

The first sync reads five-day UTC ranges from channel creation, splitting ranges
that reach 8,000 results. SQLite stores original JSON in feeds, keyed by channel
and entry ID. Each batch commits its checkpoint in sync_progress. The default
file is data/monitoring.db. Existing legacy telemetry rows are left alone.

Later starts replay ten minutes before the checkpoint and catch up through
the latest entry. Older edits or backdated inserts outside this overlap are
not automatically refreshed. Each command runs once. If a request fails,
rerun after connectivity returns. Completed batches are retained.

The report uses paired readings and flags roughly three missed one-minute uploads
as a possible interruption. Correlation cannot establish causality. Gaps cannot
identify the cause of an interruption. Only the last reading and summary
statistics are sent to the configured Ollama host.

## Web dashboard

Run `.venv/bin/python webapp.py --tailscale` from the project directory.
The process prints its URLs. Omit --tailscale for localhost only. The default
port is 8765. The app uses HTTP Basic authentication. Configure
`ADMIN_USERNAME`, `ADMIN_PASSWORD`, `TESTER_USERNAME`, and `TESTER_PASSWORD`
in `.env`. Both roles can view the dashboard and submit questions; only admins
can access the home controls and review conversation reports. Tailnet policy
also determines which peers can reach the server.
The server runs until stopped. It does not install a service.

While running, the server syncs at startup and about once a minute. The browser
refreshes once a minute. During sync failures, the dashboard uses local data
and omits any unverified trailing interruption. All times use Asia/Kolkata.
The dashboard identifies the monitored location as Sethuvalai, Vellore. Weather
notifications use the latest uploaded outside temperature, feels-like
temperature, humidity and weather condition. They are informational and do
not call an external weather-alert service.

7Hills AI interprets questions through the configured local model. Python computes the answer from SQLite. Ask one
question at a time and check the displayed date range. Use explicit dates
like 2026-11-01 to 2026-11-30 (inclusive). Examples include

- How many hours did the fan run yesterday?
- What was the highest CPU temperature last week?
- How much energy did my 2 W fan use this month?
- Were there upload gaps in the last 30 days?
- Show monthly CPU trends across all history.

Set FAN_WATTS in .env to your actual fan rating if known. Energy assumes
constant rated draw while on and one minute per ON reading. Missing samples
are excluded. Upload coverage is the sample count divided by expected reports,
capped at 100%. It cannot establish electrical uptime. Fan-on vs fan-off
averages do not isolate the effect of cooling. Partial months are included.

## Admin home controls

The homepage displays links to Lights, Water tank, and Conversation reports
only for admins. Their pages and management APIs also enforce admin access.

### Lights

Open `/lights` to view WiZ light states and control on/off, brightness, colour,
and white colour temperature. Configure `WIZ_RPI_URL` with the Raspberry Pi
controller's base URL. See [Raspberry Pi setup](rpi/README.md#wiz-light-control)
for the WiZ service installation.

### Water tank monitoring and control

Open `/tank` to view the overhead tank's fill percentage, pump state, and
reported update time, and to turn the pump on or off. Status refreshes every
30 seconds. Set `TANK_API_URL` to the tank controller's base URL. The controller
must provide `GET /api/tank` (fields: `percentage`, `pump`, `connected`, and
optionally `message` and `updated_at`) and `POST /api/tank/pump/on` and
`POST /api/tank/pump/off`. Without a configured controller, the page reports
that hardware is not connected and pump commands are unavailable.

### Conversation reports

Signed-in users can submit the current conversation using **Report conversation**.
Reports are stored as JSON files in `data/chat_reports/`. Admins can open
`/chat-reports` to view individual reports, download all reports in one JSON
file, or permanently delete all reports after confirming. Download a backup
before deleting reports you want to retain.
