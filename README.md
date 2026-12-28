# HomeMade Pi

A smart home dashboard you can talk to — runs on a Raspberry Pi, opens in any browser on your Wi-Fi.

**Want it set up at home for you?** Homeowners, families and roommates can [ask for a home setup](https://github.com/seanjames0114/homeMadePi/issues/new?title=Home%20setup%20request) (public, so leave out addresses).

**Host a vacation rental?** We're looking for pilot hosts for a guest version, where guests ask for heat, light or a scene in plain words. The guest screen is still being built. [Ask to join the pilot](https://github.com/seanjames0114/homeMadePi/issues/new?title=I%20want%20to%20pilot%20HomeMade%20Pi) (public, so leave out addresses).

---

## What it does

- 🏠 **Smart Home control** — lights, switches, thermostat, humidifier, fans, locks, scenes — all from one screen, powered by Home Assistant
- 🤖 **AI assistant** — chat to control your home ("dim the bedroom lights", "what's the temperature?"), powered by Claude Haiku
- 🗺️ **Floor plan** — a live SVG map of your apartment with colored device dots; tap to control
- ⚡ **Routines builder** — create "When / Then" automations (time, sunrise/sunset, device state → action) without opening Home Assistant
- 🌤️ **Weather** — current conditions, temperature, humidity, wind — no account needed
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
| Spotify | Browser → Flask → Spotify OAuth (admin only) |
| Kasa plugs | Flask → python-kasa → plugs directly on LAN |

The Pi holds all secrets in a `.env` file. The browser never sees your HA token, Claude key, or Spotify credentials.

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

# 4. Create your config file
cp .env.example .env
# Open .env in any text editor — at minimum set ADMIN_PASSWORD
```

Minimum `.env` to get started:
```
ADMIN_PASSWORD=mysecretpassword
SECRET_KEY=any-random-string-here
```

```bash
# 5. Start the server
python3 app.py
```

Open **http://localhost:5000** in your browser and sign in with the password you set.

> **Tip:** Add `ANTHROPIC_API_KEY` and `HOME_ASSISTANT_URL` / `HA_TOKEN` to unlock the AI chat and smart home controls. Everything else is optional.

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

```bash
# Update the system
sudo apt update && sudo apt upgrade -y

# Install git and Python tools (usually pre-installed)
sudo apt install -y git python3-pip python3-venv

# Clone the repo
git clone https://github.com/seanjames0114/homeMadePi.git
cd homeMadePi

# Create a virtual environment and install
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Configure
cp .env.example .env
nano .env
# Fill in your values, then press Ctrl+X → Y → Enter to save

# Start
python3 app.py
```

Find your Pi's IP address: `hostname -I`

Open **http://YOUR-PI-IP:5000** from any device on your Wi-Fi.

### Bookmark it as a home-screen app

**iPhone / iPad:** Open the URL in Safari → Share → **Add to Home Screen**  
**Android:** Chrome → ⋮ menu → **Add to Home Screen**

### Run automatically on boot (recommended)

```bash
sudo tee /etc/systemd/system/homemadepi.service > /dev/null << EOF
[Unit]
Description=HomeMade Pi Dashboard
After=network.target

[Service]
User=$USER
WorkingDirectory=$HOME/homeMadePi
ExecStart=$HOME/homeMadePi/venv/bin/python3 app.py
Restart=always
EnvironmentFile=$HOME/homeMadePi/.env

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable homemadepi
sudo systemctl start homemadepi
```

Useful commands:
```bash
sudo systemctl status homemadepi   # check if it's running
sudo systemctl restart homemadepi  # restart after editing .env
sudo journalctl -u homemadepi -f   # live logs
```

---

## Configuration (.env reference)

| Variable | Required | Description |
|---|---|---|
| `ADMIN_PASSWORD` | **Yes** | Password to sign in as admin (full control) |
| `GUEST_PASSWORD` | No | Second password for view-only access (can still control Spotify) |
| `SECRET_KEY` | Recommended | Random string — keeps session cookies valid across restarts. Generate: `python3 -c "import secrets; print(secrets.token_hex(32))"` |
| `HOME_ASSISTANT_URL` | For smart home | HA URL, e.g. `http://192.168.1.100:8123` or `http://homeassistant.local:8123` |
| `HA_TOKEN` | For smart home | Long-lived access token from HA (see below) |
| `ANTHROPIC_API_KEY` | For AI chat | From [console.anthropic.com](https://console.anthropic.com) — costs ~$0.001/conversation |
| `DASHBOARD_USER` | No | Default display name shown in the AI briefing, e.g. `Sean` |
| `HUE_BRIDGE_IP` | No | Philips Hue bridge IP for direct control |
| `HUE_USERNAME` | No | Hue bridge API key (press the bridge button to register) |
| `SPOTIFY_CLIENT_ID` | No | From [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) |
| `SPOTIFY_CLIENT_SECRET` | No | From Spotify developer dashboard |
| `SPOTIFY_REDIRECT_URI` | No | Must match what you set in Spotify — default: `http://localhost:5000/api/spotify/callback` |
| `PIHOLE_HOST` | No | Pi-hole URL, e.g. `http://pi.hole` or `http://192.168.1.2` |
| `PIHOLE_API_TOKEN` | No | Pi-hole v6: an app password (Settings → Web interface / API). Pi-hole v5: the API token |
| `KASA_HOSTS` | No | Comma-separated IPs for Kasa plugs (optional — auto-discovered on LAN) |
| `KASA_USERNAME` / `KASA_PASSWORD` | No | TP-Link account login — only needed for newer Kasa/Tapo plugs |
| `ICAL_URL` | No | iCal feed URL for the Planner page |
| `LATITUDE` / `LONGITUDE` | No | Your location for weather. Defaults to New York (40.71, -74.01) |

---

## Home Assistant setup

Home Assistant is the bridge between HomeMade Pi and your smart devices. You need it running somewhere on your network.

### 1. Install Home Assistant

**Option A — Dedicated Raspberry Pi (recommended)**  
Run HA OS on its own Pi. This is the most reliable setup.  
→ [home-assistant.io/installation/raspberrypi](https://www.home-assistant.io/installation/raspberrypi)

**Option B — Docker on the same Pi**  
Run HA alongside HomeMade Pi on one machine.
```bash
docker run -d \
  --name homeassistant \
  --restart=unless-stopped \
  -p 8123:8123 \
  -v $HOME/ha-config:/config \
  ghcr.io/home-assistant/home-assistant:stable
```

**Option C — VM or mini PC (NUC, etc.)**  
→ [home-assistant.io/installation/generic-x86-64](https://www.home-assistant.io/installation/generic-x86-64)

After install, open `http://YOUR-HA-IP:8123` and complete the setup wizard.

### 2. Get a long-lived access token

1. In Home Assistant, click your **profile picture** (bottom-left sidebar)
2. Scroll down to **Security** → **Long-lived access tokens**
3. Click **Create Token**, name it `HomeMade Pi`
4. **Copy the token immediately** — you won't see it again
5. Add to `.env`: `HA_TOKEN=your-token-here`
6. Add `HOME_ASSISTANT_URL=http://YOUR-HA-IP:8123`

Test it works:
```bash
curl -H "Authorization: Bearer YOUR_TOKEN" \
  http://YOUR-HA-IP:8123/api/states | python3 -m json.tool | head -40
```

### 3. What gets controlled

The dashboard reads every entity in Home Assistant automatically — nothing to configure. Supported domains:

| Domain | What it controls |
|---|---|
| `light` | Smart bulbs, LED strips, lamps |
| `switch` | Smart plugs, outlet switches |
| `climate` | Thermostats (heat, cool, fan modes, temperature) |
| `humidifier` | Smart humidifiers (on/off, target humidity) |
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
3. Add to `.env`:
   ```
   ANTHROPIC_API_KEY=sk-ant-...
   ```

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
- Change the limits at "Chat memory" in `app.py`.

The AI runs an agentic loop — it calls tools one at a time, sees the results, then keeps going until your request is fully handled.

---

## Spotify setup

Requires a Spotify Premium account.

1. Go to [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard)
2. Click **Create app**, fill in any name
3. Under **Redirect URIs**, add: `http://YOUR-PI-IP:5000/api/spotify/callback`
4. Copy **Client ID** and **Client Secret** to `.env`:
   ```
   SPOTIFY_CLIENT_ID=your-client-id
   SPOTIFY_CLIENT_SECRET=your-client-secret
   SPOTIFY_REDIRECT_URI=http://YOUR-PI-IP:5000/api/spotify/callback
   ```
5. Restart the server, go to the **Media** page, click **Connect Spotify** (admin only)

The Spotify connection is saved on the Pi (`data/spotify_token.json`), so once the admin connects, everyone signed in, guests included, can control playback.

---

## Pi-hole setup (network-wide ad blocker)

Pi-hole blocks ads for every device on your Wi-Fi — phones, TVs, everything.

**Install on your Pi:**
```bash
curl -sSL https://install.pi-hole.net | bash
```
Follow the prompts. After install, the Pi-hole admin panel is at `http://YOUR-PI-IP/admin`.

**Connect to HomeMade Pi:**
```
PIHOLE_HOST=http://localhost        # if Pi-hole is on the same Pi
PIHOLE_API_TOKEN=your-app-password # v6: Settings → Web interface / API → app password (v5: API token)
```

More info: [pi-hole.net](https://pi-hole.net) — [Install docs](https://docs.pi-hole.net/main/basic-install/)

---

## Calendar / Planner setup

The Planner page shows upcoming events from any iCal feed.

**Google Calendar:**
1. Open [calendar.google.com](https://calendar.google.com) → Settings → your calendar
2. Scroll to **Integrate calendar** → copy **Secret address in iCal format**

**iCloud:**
1. Open Calendar on Mac → right-click a calendar → Share Calendar
2. Copy the link, change `webcal://` to `https://`

**Outlook:**
1. Settings → View all Outlook settings → Calendar → Shared calendars
2. Publish a calendar and copy the ICS link

Add to `.env`:
```
ICAL_URL=https://calendar.google.com/calendar/ical/...
```

---

## Insights (usage and error logs)

Sign in as admin and open **Insights** in the sidebar. It shows page views, clicks, time per page, the health of every connected service, a grouped error log, and AI calls, tokens and estimated cost.

- Data is stored only on this device, in `data/insights.db`, and deleted after 30 days. Set `INSIGHTS_RETENTION_DAYS` in `.env` to change that.
- Chat messages and typed text are not recorded, and secrets from `.env` are hidden in error messages.
- AI cost is an estimate based on `AI_PRICES` in `telemetry.py`. Update it if you change the chat model.
- On a phone, open `/#insights` directly.

---

## Code structure

```
homeMadePi/
├── app.py                  # Flask backend — all API routes, auth, integrations
├── templates/
│   ├── index.html          # Main dashboard (single-page app)
│   └── login.html          # Login page
├── static/
│   ├── css/
│   │   └── style.css       # Design system — warm earthy light theme
│   └── js/
│       └── app.js          # Frontend — navigation, all page logic, AI chat
├── docs/
│   └── index.html          # Marketing / info site (GitHub Pages)
├── data/                   # Runtime JSON — lists, uptime hosts, etc.
├── requirements.txt
├── .env.example            # All config variables documented
└── setup.sh                # Quick-start script
```

### Backend routes

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Main dashboard (login required) |
| `GET / POST` | `/login` | Login page |
| `POST` | `/logout` | Sign out |
| `GET` | `/api/ha/states` | All Home Assistant entity states |
| `POST` | `/api/ha/service` | Call any HA service (turn on/off, set value, etc.) |
| `GET` | `/api/ha/automations` | List HA automations |
| `POST` | `/api/ha/automation/create` | Create a new automation |
| `POST` | `/api/ha/automation/toggle` | Enable or disable an automation |
| `DELETE` | `/api/ha/automation/delete/<id>` | Delete an automation |
| `GET` | `/api/weather` | Current weather via Open-Meteo |
| `GET` | `/api/system` | Pi CPU / RAM / disk / temperature |
| `GET` | `/api/pihole/stats` | Pi-hole query statistics |
| `POST` | `/api/pihole/toggle` | Enable or disable Pi-hole blocking |
| `POST` | `/api/telemetry` | Record page views, clicks and browser errors |
| `DELETE` | `/api/chat/<id>` | Forget a chat |
| `GET` | `/api/insights?days=1` | Usage and error report (admin only; 1, 7 or 30 days) |
| `POST` | `/api/chat` | AI chat — agentic tool-use loop |
| `GET` | `/api/spotify/auth` | Start Spotify OAuth (admin only) |
| `GET` | `/api/spotify/callback` | Spotify OAuth callback |
| `GET` | `/api/spotify/status` | Current playback state |
| `POST` | `/api/spotify/control` | Play, pause, skip, volume |
| `GET` | `/api/kasa/devices` | Discover Kasa smart plugs on LAN |
| `POST` | `/api/kasa/control` | Control a Kasa plug |
| `GET` | `/api/calendar` | Calendar events from iCal feed |
| `GET / POST / DELETE` | `/api/list/<name>` | Shared lists (todo, groceries, etc.) |
| `GET / POST / DELETE` | `/api/uptime/hosts` | Uptime monitor hosts |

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
                 get_sensor · get_weather
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `Address already in use` | Another process has port 5000. Run: `fuser -k 5000/tcp` then restart |
| Dashboard redirects to login loop | Make sure `ADMIN_PASSWORD` is set in `.env` and you restarted after editing |
| HA devices not loading | Verify `HOME_ASSISTANT_URL` and `HA_TOKEN`. Test: `curl -H "Authorization: Bearer YOUR_TOKEN" http://YOUR-HA-IP:8123/api/` |
| AI chat says "not configured" | Add `ANTHROPIC_API_KEY` to `.env` and restart |
| Icons show as empty squares | Font Awesome loads from a CDN — your Pi needs internet access |
| Can't reach dashboard from phone | Phone and Pi must be on the same Wi-Fi. Find Pi IP with `hostname -I` |
| Spotify auth fails | Check `SPOTIFY_REDIRECT_URI` in both `.env` and your Spotify developer dashboard — they must match exactly |
| Session expires every restart | Set a fixed `SECRET_KEY` in `.env` |
| Pi-hole stats not loading | Check `PIHOLE_HOST` and `PIHOLE_API_TOKEN`. Test: `curl http://YOUR-PIHOLE/api/stats` |

---

## License

MIT — do whatever you want with it.
