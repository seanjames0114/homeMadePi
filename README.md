# HomeMade Pi

The smart home your family can use without asking you. It runs on a Raspberry Pi, opens in any browser at home or away, and uses Home Assistant underneath.

---

## What it does

- 🔔 **Needs attention** — the home screen shows problems and what to do about them ("Low water · Refill the tank"), not a wall of readings
- ↩️ **What happened** — who or what changed a device, with one-tap undo
- 📲 **Phone alerts** — low water, a dead battery, a door left open or a device that dropped off, without opening the dashboard
- 🌍 **Away from home** — a free `https://` address that only phones you approve can use; no app, no router changes
- ⚙️ **Settings page** — connect everything by pasting it in the browser; no files to edit
- 🏡 **Home, Away and Night** — one tap sets the whole house
- 💡 **Routines that suggest themselves** — it notices what you do at the same time most days and offers to do it for you
- 🖼️ **Wall screen** — an always-on view for a tablet, at `/wall`
- 🎟️ **Guest passes** — a QR code that gives someone control of chosen rooms until a set time
- ✋ **AI that asks first** — unlocking, opening, heating changes and restarts wait for you to press Confirm
- 🏠 **Smart Home control** — lights, switches, thermostat, humidifier, fans, locks, scenes — all from one screen, powered by Home Assistant
- 🤖 **AI assistant** — chat to control your home ("dim the bedroom lights", "what's the temperature?"), powered by Claude Haiku
- 🗺️ **Floor plan** — every room in Home Assistant with its devices; drag the rooms to match your real home
- ⚡ **Routines builder** — create "When / Then" automations (time, sunrise/sunset, device state → action) without opening Home Assistant
- 🌤️ **Weather** — current conditions, temperature, humidity, wind for your town — no account needed
- 🛡️ **Ad blocker** — Pi-hole stats and on/off toggle
- 🎵 **Music** — Spotify playback control
- 📅 **Planner** — calendar events from Google, iCloud, Outlook or any iCal feed
- 🌐 **Network** — uptime monitor, shared todo and grocery lists
- 🔑 **Login** — password-gated with admin (full control) and optional guest (view-only) roles
- 📱 **Responsive** — tab bar on phones, sidebar on tablets; works great as a home-screen web app on iPad

---

## Architecture

```mermaid
graph TD
    Browser["📱 Browser / iPad / iPhone"] -->|"HTTP on LAN"| Flask["🖥️ Flask Server\n(Raspberry Pi :5000)"]
    Phone["📱 Approved phone, away from home"] -->|"HTTPS, Tailscale Funnel"| Flask
    Flask -->|"REST API + Token"| HA["🏠 Home Assistant\n(:8123)"]
    Flask -->|"Tool calls"| Claude["🤖 Claude AI\n(Anthropic API)"]
    Flask -->|"Weather"| OpenMeteo["🌤️ Open-Meteo\n(free, no key)"]
    Flask -->|"DNS queries"| PiHole["🛡️ Pi-hole\n(optional)"]
    Flask -->|"OAuth"| Spotify["🎵 Spotify\n(optional)"]
    Flask -->|"Python-kasa LAN"| KasaPlugs["🔌 Kasa Smart Plugs\n(LAN, no cloud)"]
    HA --> Lights["💡 Lights\n(Hue, LIFX, Govee…)"]
    HA --> Climate["🌡️ Thermostat\n(ecobee, Nest…)"]
    HA --> Sensors["📡 Sensors\n(Govee, Aqara…)"]
    HA --> Locks["🔒 Smart Locks"]
```

### How data flows

**Your browsers talk only to the Pi.** There is no HomeMade Pi cloud, no account to create with this project.

| Action | Path |
|---|---|
| Tap a device | Browser → Flask → HA REST API → device |
| AI chat | Browser → Flask → Claude API → HA REST API (tool calls) → Claude → Browser |
| Weather | Flask → Open-Meteo (free, coordinates only) |
| Login | Flask session cookie — password never leaves the Pi |
| Away from home | Approved phone → Tailscale Funnel (encrypted, unlocked only on the Pi) → Flask |
| Spotify | Browser → Flask → Spotify OAuth (admin only) |
| Kasa plugs | Flask → python-kasa → plugs directly on LAN |

You paste your keys on the **Settings** page once, and the Pi keeps them in a `.env` file you never need to open. They are never sent back to a browser.

---

## Quick start: Run on your computer first

Test the dashboard on your Mac, Windows PC, or Linux machine before touching the Pi. It works without any smart home hardware — weather and system stats load right away; HA sections show a setup card until you connect.

### Prerequisites

- **Python 3.10+** — [python.org/downloads](https://www.python.org/downloads/)
- **Git** — [git-scm.com](https://git-scm.com)

### Steps

```bash
# 1. Clone the repo
git clone https://github.com/seanjames0114/homeMadePi.git
cd homeMadePi

# 2. Create a virtual environment
python3 -m venv venv
source venv/bin/activate       # Mac / Linux
# venv\Scripts\activate        # Windows (Command Prompt)
# venv\Scripts\Activate.ps1    # Windows (PowerShell)

# 3. Install dependencies
pip install -r requirements.txt

# 4. Start the server
python3 app.py
```

Open **http://localhost:5000** in your browser and choose a password. Then open **Settings** to connect Home Assistant, the AI assistant and anything else you use. Everything is optional.

---

## Deploy to Raspberry Pi

### What you need

| Item | Notes |
|---|---|
| Raspberry Pi 3B+ or newer | Pi 4 (2 GB RAM) recommended |
| Raspberry Pi OS | 64-bit Lite or Desktop — [raspberrypi.com/software](https://www.raspberrypi.com/software/) |
| SD card | 16 GB+ |
| Pi connected to your Wi-Fi | Same network as your phone/tablet |

### Set up the Pi (SSH in or use a keyboard)

You need the 64-bit version of Raspberry Pi OS. One command installs Docker, Home Assistant, the dashboard and automatic restarts:

```bash
sudo apt install -y git
git clone https://github.com/seanjames0114/homeMadePi.git
cd homeMadePi
bash setup.sh
```

It asks you to choose a password, then prints two addresses to open. Create your Home Assistant account at the first, and connect it on the **Settings** page of the second. It is safe to run again, for example after `git pull`.

### Bookmark it as a home-screen app

**iPhone / iPad:** Open the URL in Safari → Share → **Add to Home Screen**  
**Android:** Chrome → ⋮ menu → **Add to Home Screen**

Useful commands:
```bash
sudo systemctl status homemadepi   # check if it's running
sudo systemctl restart homemadepi  # restart it
sudo journalctl -u homemadepi -f   # live logs
```

---

## Settings

Sign in as admin and open **Settings**. Paste what you have, choose **Save**, and it works right away. Most details are checked before they're saved. You never need to edit a file or restart.

| Setting | What you need |
|---|---|
| Home Assistant | Its address and a token (see below) |
| Weather | Your town. It shows New York until you choose |
| AI assistant | A key from [console.anthropic.com](https://console.anthropic.com), about $0.001 per conversation |
| Calendar | The private link to your calendar |
| Spotify | An app's Client ID and secret. Needs Spotify Premium |
| Pi-hole | Its address and an app password |
| Philips Hue, Kasa | Only for homes without Home Assistant |
| Guest password | Lets people look around and play music, nothing else |
| Your password | Changing it signs out every other device |

If you'd rather edit settings by hand, copy `.env.example` to `.env`, change it, and restart. `SPOTIFY_REDIRECT_URI` and `INSIGHTS_RETENTION_DAYS` can only be set there; the defaults suit most homes.

**Forgot your password?** On the Pi, delete the `ADMIN_PASSWORD` line from `.env`, restart the dashboard, and choose a new one in the browser at home.

---

## Home Assistant setup

Home Assistant is the bridge between HomeMade Pi and your smart devices. You need it running somewhere on your network.

### 1. Install Home Assistant

**If you ran `setup.sh`, it's already installed. Skip to step 2.** Otherwise, choose one:

**Option A — Dedicated Raspberry Pi**  
Run HA OS on its own Pi, separate from the dashboard.  
→ [home-assistant.io/installation/raspberrypi](https://www.home-assistant.io/installation/raspberrypi)

**Option B — Docker on the same Pi (what `setup.sh` does)**  
Run HA alongside HomeMade Pi on one machine. This needs 64-bit Raspberry Pi OS; a Pi with 4 GB of RAM is comfortable.
```bash
curl -fsSL https://get.docker.com | sudo sh

sudo docker run -d \
  --name homeassistant \
  --restart=unless-stopped \
  --privileged \
  --network=host \
  -e TZ=America/New_York \
  -v $HOME/ha-config:/config \
  -v /run/dbus:/run/dbus:ro \
  ghcr.io/home-assistant/home-assistant:stable
```
`--network=host` lets HA discover devices, and `/run/dbus` gives it Bluetooth. On the Settings page, its address is `http://localhost:8123`.

Then let the dashboard show and restart the container, and restart it automatically if it freezes:
```bash
bash deploy/install-ha-control.sh
```
See [Home Assistant status and restarts](#home-assistant-status-and-restarts).

**On a Windows or Mac computer, for testing** — install [Docker Desktop](https://www.docker.com/products/docker-desktop/), then:
```bash
docker run -d --name homeassistant --restart=unless-stopped -p 8123:8123 -e TZ=America/New_York -v ha-config:/config ghcr.io/home-assistant/home-assistant:stable
```
Automatic discovery and Bluetooth don't work this way, but you can add devices by IP address. To try the dashboard with pretend devices, turn on HA's demo and restart it:
```bash
docker exec homeassistant sh -c "echo 'demo:' >> /config/configuration.yaml"
docker restart homeassistant
```

**Option C — VM or mini PC (NUC, etc.)**  
→ [home-assistant.io/installation/generic-x86-64](https://www.home-assistant.io/installation/generic-x86-64)

After install, open `http://YOUR-HA-IP:8123` and complete the setup wizard.

### 2. Get a long-lived access token

1. In Home Assistant, click your **profile picture** (bottom-left sidebar)
2. Scroll down to **Security** → **Long-lived access tokens**
3. Click **Create Token**, name it `HomeMade Pi`
4. **Copy the token immediately** — you won't see it again
5. In the dashboard, open **Settings → Home Assistant**, check the address, and paste the token

Test it works:
```bash
curl -H "Authorization: Bearer YOUR_TOKEN" \
  http://YOUR-HA-IP:8123/api/states | python3 -m json.tool | head -40
```

### 3. What gets controlled

The dashboard shows one card per device, grouped by the room you set in Home Assistant — nothing to configure. Everything a device reports is shown; these kinds also get their own controls:

| Domain | What it controls |
|---|---|
| `light` | Smart bulbs, LED strips, lamps |
| `switch` | Smart plugs, outlet switches |
| `climate` | Thermostats (heat, cool, fan modes, temperature) |
| `humidifier` | Smart humidifiers (on/off, target humidity) |
| `number` / `select` | A device's own settings, such as mist level or night light |
| `fan` | Smart fans (on/off, speed) |
| `lock` | Smart door locks |
| `scene` | Pre-configured HA scenes |
| `automation` | Listed in Routines; create/toggle/delete from the builder |
| `sensor` | Temperature, humidity, energy, air quality readings |
| `binary_sensor` | Door/window open/close, motion, smoke |
| `media_player` | Chromecast, Apple TV, Sonos, speakers |
| `cover` | Smart blinds, garage doors, roller shades |
| `input_boolean` | HA virtual switches |

### 4. Recommended devices

All of these have official Home Assistant integrations.

**Lights**
- [Philips Hue](https://www.philips-hue.com) — Zigbee, most reliable, great HA integration
- [LIFX](https://www.lifx.com) — Wi-Fi, no hub needed
- [Govee](https://www.govee.com) — affordable, BLE + Wi-Fi

**Temperature & Humidity Sensors**
- **Govee H5074** — the sensor this project was built with
- [Aqara Temperature & Humidity Sensor](https://www.aqara.com) — Zigbee, very accurate, long battery life
- [SwitchBot Meter Plus](https://www.switch-bot.com) — Bluetooth, also shows on a screen

**Smart Plugs**
- [TP-Link Kasa EP25](https://www.kasasmart.com) — Wi-Fi, energy monitoring, controlled directly by this app via python-kasa (no HA needed)
- Sonoff S31 (flashed with Tasmota) — cheap, local control

**Thermostats**
- [ecobee SmartThermostat](https://www.ecobee.com) — best HA integration, works fully local
- [Google Nest](https://store.google.com/us/category/connected_home) — works with HA, requires cloud

**Humidifiers / Air Purifiers**
- Levoit Core 300S / 400S — official HA integration via VeSync add-on
- Dyson — via [ha-dyson](https://github.com/libdyson-wg/ha-dyson) custom integration

**Smart Locks**
- [Schlage Encode Plus](https://www.schlage.com) — Z-Wave / Matter, rock solid
- [Yale Assure Lock 2](https://www.yalehome.com) — Z-Wave, works great

**Zigbee Coordinator** (needed for Hue, Aqara, most Zigbee devices)
- Sonoff Zigbee 3.0 USB Dongle Plus — cheapest option, plug into the Pi
- [ConBee II](https://phoscon.de/en/conbee2) — reliable USB stick

---

## AI Chat setup

The AI assistant can control your home in plain English and answer questions about your devices, weather, and sensor readings.

1. Create a free account at [console.anthropic.com](https://console.anthropic.com)
2. Go to **API Keys** → **Create new secret key**
3. Paste it in **Settings → AI assistant**

The dashboard uses **Claude Haiku 5.5** — the fastest and cheapest model.  
Typical cost: ~$0.001 per conversation (essentially free for home use).

**What the AI can do:**
- Turn devices on/off ("turn off all the lights")
- Adjust brightness, temperature, humidity
- Activate scenes ("run the movie night scene")
- Read sensor data ("what's the temperature in the bedroom?")
- Show a daily briefing on page load (weather + device states), built without AI so it uses no tokens
- Answer any question about your home

**Memory and cost**
- Claude remembers the current chat, including what its tools returned. After 10 questions, only the latest 6 are kept, and a line in the chat shows where its memory starts.
- Each reply shows its tokens and estimated cost, with a running total for the chat. Repeated context is cached, so it is billed at about a tenth of the price.
- Chats are held in the server's memory only. **Clear chat**, refreshing the page, 12 idle hours or restarting the app all start fresh.
- Change the limits at the top of `homemadepi/services/assistant/memory.py`.

The AI runs an agentic loop — it calls tools one at a time, sees the results, then keeps going until your request is fully handled.

---

## Spotify setup

Requires a Spotify Premium account.

1. Set up [access away from home](#phone-alerts-and-access-away-from-home) first. Spotify needs a secure `https://` address to send you back to.
2. Go to [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) and click **Create app**
3. Under **Redirect URIs**, add the address shown in **Settings → Spotify**
4. Copy the **Client ID** and **Client Secret** into **Settings → Spotify**
5. Go to the **Media** page and click **Connect Spotify** (admin only)

The Spotify connection is saved on the Pi (`data/spotify_token.json`), so once the admin connects, everyone signed in, guests included, can control playback.

---

## Pi-hole setup (network-wide ad blocker)

Pi-hole blocks ads for every device on your Wi-Fi — phones, TVs, everything.

**Install on your Pi:**
```bash
curl -sSL https://install.pi-hole.net | bash
```
Follow the prompts. After install, the Pi-hole admin panel is at `http://YOUR-PI-IP/admin`.

**Connect to HomeMade Pi:** in Pi-hole, create an app password (Settings → Web interface / API; on v5, copy the API token). Paste it in **Settings → Pi-hole**. If Pi-hole is on the same Pi, its address is `http://localhost`.

More info: [pi-hole.net](https://pi-hole.net) — [Install docs](https://docs.pi-hole.net/main/basic-install/)

---

## Calendar / Planner setup

The Planner page shows upcoming events from any iCal feed.

**Google Calendar:**
1. Open [calendar.google.com](https://calendar.google.com) → Settings → your calendar
2. Scroll to **Integrate calendar** → copy **Secret address in iCal format**

**iCloud:**
1. Open Calendar on Mac → right-click a calendar → Share Calendar
2. Copy the link

**Outlook:**
1. Settings → View all Outlook settings → Calendar → Shared calendars
2. Publish a calendar and copy the ICS link

Paste the link in **Settings → Calendar**.

---

## Guest passes

Open **Guest Passes** (admin only), choose a name, rooms and how long, and have your guest scan the QR code while on your Wi-Fi. They see only the devices in those rooms and can do nothing else. Locks, garage doors and blinds are left out unless you tick the box. End a pass at any time from the same page.

Anyone who has the link can use it until it ends, so share it like a key.

---

## What happened, and undo

The **What Happened** tile (admin only) lists the last 24 hours: changes made here, by the assistant, by guests, by routines, in the Home Assistant app, or by the device itself. Changes made here can be undone. Names come from the name each person sets on the AI Assistant page, so treat them as labels and not proof.

---

## Phone alerts and access away from home

Run this on the Pi (the installer also offers it), and follow the links it shows:

```bash
bash deploy/install-remote-access.sh
```

This gives your dashboard a free `https://` address that works on any phone, anywhere. You sign in to [Tailscale](https://tailscale.com) once, on the Pi. Phones need no app, there is no domain to buy, and no router settings change. The new address can take up to 10 minutes to start working.

**To add a phone:**

1. At home, open **Phone & Alerts** on any screen and choose **Approve a phone**.
2. Scan the QR code with the phone and choose **Approve this device**, then sign in.
3. On an iPhone, tap **Share → Add to Home Screen**, open it from there, and type the same code once more. Apple only allows alerts that way.
4. On the phone, open **Phone & Alerts** and turn on alerts.

**How it stays private:** the address can be opened by anyone, but an unapproved device sees only a page asking for a code. Codes are made at home, last 10 minutes, and stop after too many wrong guesses. Approved phones still need the password, and you can remove one at any time. The connection is encrypted all the way to your Pi, so Tailscale can't read it. The address itself is listed publicly, like every `https://` address, so choose a Pi name you don't mind others seeing.

Tailscale calls this feature Funnel. It is in beta, has a speed limit, and is free for personal use.

The Pi checks once a minute, only while a phone is signed up. Problems must last a little while before they alert, each alerts once, and only urgent ones come through at night. Alerts are encrypted on the Pi and delivered by the phone's own service (Apple, Google, Mozilla or Microsoft). To undo remote access: `sudo tailscale funnel reset`.

---

## Home Assistant status and restarts

The **Insights** page (admin only) shows whether Home Assistant is answering, whether it accepts your token, and whether its container is running. There are three ways it gets restarted:

- **Automatically** — a systemd timer checks every minute. After 5 failed checks in a row it restarts the container, at most 3 times in 24 hours. It waits 15 minutes after a start, and never touches a container you stopped yourself. Log: `journalctl -u homemadepi-ha-watch`
- **Restart button** on Insights
- **Ask the assistant** — "restart Home Assistant", then press Confirm

`deploy/install-ha-control.sh` sets this up. The dashboard's user may run only two commands as root: the status check and the restart of this one container. Don't add that user to the `docker` group, which amounts to full root access.

To pause the automatic restarts: `sudo systemctl disable --now homemadepi-ha-watch.timer`

---

## Insights (usage and error logs)

Sign in as admin and open **Insights** in the sidebar. It shows page views, clicks, time per page, the health of every connected service, a grouped error log, and AI calls, tokens and estimated cost.

- Data is stored only on this device, in `data/insights.db`, and deleted after 30 days. Set `INSIGHTS_RETENTION_DAYS` in `.env` to change that, and restart.
- The activity log lists device actions (and whether Home Assistant confirmed them), connection changes, restarts and sign-ins.
- Chat messages and typed text are not recorded, and secrets from `.env` are hidden in error messages.
- AI cost is an estimate based on `AI_PRICES` in `homemadepi/telemetry/ai.py`. Update it if you change the chat model.
- On a phone, open `/#insights` directly.

---

## Code structure

```
homeMadePi/
├── app.py                      # Starts the server
├── homemadepi/
│   ├── __init__.py             # create_app(): builds the Flask app
│   ├── config.py               # Settings, read from .env
│   ├── server.py               # The web server: one entrance for home, one for outside
│   ├── auth.py                 # Who gets in: approved devices, admin/guest rules, login throttling
│   ├── storage.py              # JSON files in data/
│   ├── routes/                 # Web addresses, one file per area
│   ├── services/               # Integrations: Home Assistant, Spotify, Pi-hole…
│   │   └── assistant/          # AI chat: agent loop, tools, memory
│   ├── telemetry/              # Insights: records, stores and reports usage and errors
│   ├── templates/              # index.html, plus pages/ and partials/
│   └── static/
│       ├── css/                # main.css loads base/, layout/, components/, pages/
│       └── js/                 # main.js starts core/ and features/
├── setup.sh                    # Installs everything on a Pi
├── deploy/                     # Pi scripts: Home Assistant restarts, access away from home
├── tests/
├── docs/                       # Marketing site (GitHub Pages)
└── data/                       # Saved while running: lists, routines, approved phones, insights.db
```

A request goes from a **route** (checks the input) to a **service** (does the work). Services don't handle web requests, and routes don't call outside services themselves.

To add a feature: write a service, add a blueprint in `routes/` and list it in `routes/__init__.py`, then add a script in `static/js/features/`. For a new page, also add a template in `templates/pages/`, include it in `index.html`, and add it to `PAGES` in `static/js/main.js`.

### Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests use fake services, so they never touch your devices, `.env` or saved data.

### Backend routes

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | The dashboard (login required) |
| `GET` | `/wall` | The wall screen |
| `GET / POST` | `/approve` | Approve a phone with a code made at home |
| `GET / POST` | `/login` | Sign in, or choose a password on the first visit |
| `POST` | `/logout` | Sign out |
| `GET` | `/api/system` | CPU, memory, disk, temperature and network totals |
| `GET` | `/api/weather?lat=&lon=` | Weather from Open-Meteo, for your town unless a place is given |
| `GET` | `/api/ha/states` | Home Assistant devices |
| `POST` | `/api/ha/service` | Call any Home Assistant service |
| `GET` | `/api/ha/status` | Home Assistant and container status (admin only) |
| `POST` | `/api/ha/restart` | Restart the Home Assistant container (admin only) |
| `GET` | `/api/history` | What changed in the last 24 hours (admin only) |
| `POST` | `/api/history/<id>/undo` | Undo a change (admin only) |
| `GET / POST` | `/api/passes` | List or create guest passes (admin only) |
| `DELETE` | `/api/passes/<id>` | End a guest pass (admin only) |
| `GET` | `/pass/<token>` | Sign in with a guest pass |
| `GET / POST` | `/api/setup/home-assistant` | Find or connect Home Assistant (admin only) |
| `GET` | `/api/setup/settings` | What is set up, without any secrets (admin only) |
| `PUT / DELETE` | `/api/setup/settings/<group>` | Check and save, or remove, one group of settings (admin only) |
| `POST` | `/api/setup/password` | Change the password and sign out other devices (admin only) |
| `GET` | `/api/setup/remote-access` | Whether access away from home is ready, and its address (admin only) |
| `GET` | `/api/devices` | Approved phones (admin only) |
| `POST` | `/api/devices/code` | Make an approval code (admin only, at home only) |
| `DELETE` | `/api/devices/<device_id>` | Remove an approved phone (admin only) |
| `GET / PUT` | `/api/alerts` | What to alert about (admin only) |
| `POST` | `/api/alerts/devices` | Turn on alerts for a phone (admin only) |
| `DELETE` | `/api/alerts/devices/<device_id>` | Turn them off (admin only) |
| `POST` | `/api/alerts/devices/<device_id>/test` | Send a test alert (admin only) |
| `GET` | `/sw.js` | Shows alerts on the phone |
| `GET` | `/api/home/modes` | Home, Away and Night |
| `PUT` | `/api/home/modes/<mode>` | Change what a mode does (admin only) |
| `POST` | `/api/home/modes/<mode>/use` | Switch to a mode (admin only) |
| `GET / PUT` | `/api/home/floor-plan` | Read or save where the rooms are |
| `GET` | `/api/home/suggestions` | Suggested routines (admin only) |
| `POST` | `/api/home/suggestions/dismiss` | Hide a suggestion (admin only) |
| `POST` | `/api/chat/confirm/<id>` | Run an action the assistant asked about |
| `GET` | `/api/ha/automations` | List automations |
| `GET` | `/api/ha/automations/<automation_id>` | One automation, for editing |
| `POST` | `/api/ha/automations/create` | Create an automation |
| `POST` | `/api/ha/automations/toggle` | Turn an automation on or off |
| `POST` | `/api/ha/automations/delete` | Delete an automation |
| `POST` | `/api/chat` | Send a message to the AI assistant |
| `DELETE` | `/api/chat/<chat_id>` | Forget a conversation |
| `GET` | `/api/spotify/auth` | Start Spotify sign-in (admin only) |
| `GET` | `/api/spotify/callback` | Finish Spotify sign-in. Works once, for the browser that started it |
| `GET` | `/api/spotify/current` | What is playing |
| `POST` | `/api/spotify/control` | Play, pause, skip, volume, shuffle, repeat |
| `GET` | `/api/pihole/status` | Ad blocker statistics |
| `POST` | `/api/pihole/toggle` | Turn ad blocking on or off |
| `GET` | `/api/lights/hue` | Hue lights |
| `PUT` | `/api/lights/hue/<light_id>` | Switch or dim a Hue light |
| `POST` | `/api/lights/hue/register` | Pair with the Hue bridge (press its button first) |
| `GET` | `/api/plugs` | Find Kasa plugs |
| `POST` | `/api/plugs/<ip>/toggle` | Switch a Kasa plug |
| `GET` | `/api/calendar` | Calendar events for the next two weeks |
| `GET / POST` | `/api/list/<listname>` | Read or add to a list (todo or grocery) |
| `PATCH / DELETE` | `/api/list/<listname>/<item_id>` | Change or delete an item |
| `GET` | `/api/network/devices` | Devices on the network |
| `GET` | `/api/network/uptime` | Check every saved host |
| `GET / POST` | `/api/network/uptime/hosts` | List or add hosts |
| `DELETE` | `/api/network/uptime/hosts/<host_id>` | Delete a host |
| `GET` | `/api/insights?days=1` | Usage and error report (admin only; 1, 7 or 30 days) |
| `POST` | `/api/telemetry` | Usage events from the browser |

### How the AI tool loop works

```
User sends a message
        │
        ▼
  POST /api/chat
        │
        ▼
Claude Haiku 5.5
  (sees message + device context)
        │
        ├─── calls tool: get_devices ──────────► GET /api/ha/states
        │                                                │
        │◄────────────────────────────────── device list ┘
        │
        ├─── calls tool: control_device ───────► POST /api/ha/service
        │                                                │
        │◄────────────────────────────── service result ┘
        │
        ▼ (repeats up to 10 times until stop_reason != "tool_use")
        │
        ▼
  Final text response → browser

Available tools: get_devices · control_device · set_light ·
                 set_climate · set_humidifier · run_scene ·
                 get_sensor · get_weather · restart_home_assistant
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `Address already in use` | Another process has port 5000. Run: `fuser -k 5000/tcp` then restart |
| HA devices not loading | Check the address and token in **Settings → Home Assistant**. Test: `curl -H "Authorization: Bearer YOUR_TOKEN" http://YOUR-HA-IP:8123/api/` |
| AI chat says "not configured" | Add a key in **Settings → AI assistant** |
| Can't reach dashboard from phone | At home, use the Pi's address (`hostname -I`) on the same Wi-Fi. Away from home, use the `https://` address on **Phone & Alerts** |
| Phone says it isn't approved | At home, open **Phone & Alerts → Approve a phone** |
| Spotify auth fails | The Redirect URI in your Spotify app must exactly match the address in **Settings → Spotify** |
| Pi-hole stats not loading | Check the address and password in **Settings → Pi-hole** |

---

## License

MIT — do whatever you want with it.
