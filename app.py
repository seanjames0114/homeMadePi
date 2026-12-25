import asyncio
import base64
import hmac
import json
import os
import re
import secrets
import subprocess
import threading
import time
import urllib.parse
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import psutil
import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, session, url_for

load_dotenv()

import telemetry  # reads .env values, so it must come after load_dotenv()

try:
    from kasa import Discover
    KASA_AVAILABLE = True
except ImportError:
    KASA_AVAILABLE = False

try:
    import anthropic as _anthropic
    ANTHROPIC_AVAILABLE = True
except ImportError:
    ANTHROPIC_AVAILABLE = False

try:
    from icalendar import Calendar as ICalendar
    ICAL_AVAILABLE = True
except ImportError:
    ICAL_AVAILABLE = False

# ── Config ────────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

SPOTIFY_CLIENT_ID     = os.environ.get("SPOTIFY_CLIENT_ID", "")
SPOTIFY_CLIENT_SECRET = os.environ.get("SPOTIFY_CLIENT_SECRET", "")
SPOTIFY_REDIRECT_URI  = os.environ.get("SPOTIFY_REDIRECT_URI", "http://localhost:5000/api/spotify/callback")
PIHOLE_API_TOKEN      = os.environ.get("PIHOLE_API_TOKEN", "")
PIHOLE_HOST           = os.environ.get("PIHOLE_HOST", "http://pi.hole")
HUE_BRIDGE_IP         = os.environ.get("HUE_BRIDGE_IP", "")
HUE_USERNAME          = os.environ.get("HUE_USERNAME", "")
HOME_ASSISTANT_URL    = os.environ.get("HOME_ASSISTANT_URL", "http://homeassistant.local:8123")
HA_TOKEN              = os.environ.get("HA_TOKEN", "")
ICAL_URL              = os.environ.get("ICAL_URL", "")
KASA_HOSTS            = [h.strip() for h in os.environ.get("KASA_HOSTS", "").split(",") if h.strip()]
ANTHROPIC_API_KEY     = os.environ.get("ANTHROPIC_API_KEY", "")
DASHBOARD_USER        = os.environ.get("DASHBOARD_USER", "there")
ADMIN_PASSWORD        = os.environ.get("ADMIN_PASSWORD", "")
GUEST_PASSWORD        = os.environ.get("GUEST_PASSWORD", "")

app.permanent_session_lifetime = timedelta(days=30)

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)
telemetry.install(app, DATA_DIR / "insights.db")

# ── Auth ──────────────────────────────────────────────────────────────────────
_PUBLIC_ENDPOINTS = {"login", "static"}
_GUEST_WRITE_PATHS = {"/api/spotify/control", "/api/telemetry"}
_ADMIN_ONLY_GET_PATHS = {"/api/spotify/auth", "/api/spotify/callback", "/api/insights"}
_login_failures: dict = {}
_MAX_FAILURES, _LOCKOUT_SECS = 5, 300

def _locked_out(ip: str) -> bool:
    count, since = _login_failures.get(ip, (0, 0))
    if time.time() - since > _LOCKOUT_SECS:
        _login_failures.pop(ip, None)
        return False
    return count >= _MAX_FAILURES

def _record_failure(ip: str):
    count, since = _login_failures.get(ip, (0, time.time()))
    if time.time() - since > _LOCKOUT_SECS:
        count, since = 0, time.time()
    _login_failures[ip] = (count + 1, since)

def _password_matches(given: str, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())

@app.before_request
def require_login():
    if request.endpoint in _PUBLIC_ENDPOINTS:
        return None
    role = session.get("role")
    is_api = request.path.startswith("/api/")
    if role not in ("admin", "guest"):
        if is_api:
            return jsonify({"error": "login_required"}), 401
        return redirect(url_for("login"))
    if role == "guest":
        is_write = request.method not in ("GET", "HEAD", "OPTIONS")
        if (is_write and request.path not in _GUEST_WRITE_PATHS) or request.path in _ADMIN_ONLY_GET_PATHS:
            return jsonify({"error": "admin_only"}), 403
    return None

@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("role") in ("admin", "guest"):
        return redirect(url_for("index"))
    error = None
    if not ADMIN_PASSWORD:
        error = "No ADMIN_PASSWORD set. Add it to .env and restart."
    elif request.method == "POST":
        ip = request.remote_addr or "?"
        if _locked_out(ip):
            error = "Too many attempts. Try again in a few minutes."
        else:
            pw = request.form.get("password", "")
            role = ("admin" if _password_matches(pw, ADMIN_PASSWORD)
                    else "guest" if _password_matches(pw, GUEST_PASSWORD)
                    else None)
            if role:
                _login_failures.pop(ip, None)
                session.clear()
                session["role"] = role
                session.permanent = True
                telemetry.record("login", "success")
                return redirect(url_for("index"))
            _record_failure(ip)
            telemetry.record("login", "failed", ok=0)
            time.sleep(0.5)
            error = "Wrong password. Try again."
    return render_template("login.html", error=error, guest_enabled=bool(GUEST_PASSWORD))

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))

# ── Data helpers ──────────────────────────────────────────────────────────────
def load_json(name: str) -> list:
    path = DATA_DIR / f"{name}.json"
    try:
        return json.loads(path.read_text()) if path.exists() else []
    except Exception as e:
        telemetry.error("Dashboard", f"Could not read {path.name}: {e}", e)
        return []

def save_json(name: str, data):
    tmp = DATA_DIR / f"{name}.tmp"
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(DATA_DIR / f"{name}.json")

# ── Main ──────────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html",
        spotify_client_id=SPOTIFY_CLIENT_ID,
        spotify_redirect_uri=SPOTIFY_REDIRECT_URI,
        home_assistant_url=HOME_ASSISTANT_URL,
        ha_token_set=bool(HA_TOKEN),
        hue_configured=bool(HUE_BRIDGE_IP and HUE_USERNAME),
        hue_bridge_ip=HUE_BRIDGE_IP,
        kasa_available=KASA_AVAILABLE,
        ai_configured=bool(ANTHROPIC_AVAILABLE and ANTHROPIC_API_KEY),
        dashboard_user=DASHBOARD_USER,
        role=session.get("role", "admin"),
    )

# ── System ────────────────────────────────────────────────────────────────────
@app.route("/api/system")
def system_stats():
    cpu = psutil.cpu_percent(interval=0.5)
    freq = psutil.cpu_freq()
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    temp = None
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            temp = int(f.read().strip()) / 1000.0
    except OSError:
        try:
            r = subprocess.run(["vcgencmd", "measure_temp"], capture_output=True, text=True, timeout=2)
            if r.returncode == 0:
                temp = float(r.stdout.replace("temp=", "").replace("'C\n", ""))
        except Exception:
            pass
    return jsonify({
        "cpu":    {"percent": cpu, "freq": freq.current if freq else None},
        "memory": {"percent": mem.percent, "used": mem.used, "total": mem.total},
        "disk":   {"percent": disk.percent, "used": disk.used, "total": disk.total},
        "temperature": temp,
        "network": {"bytes_sent": net.bytes_sent, "bytes_recv": net.bytes_recv},
    })

# ── Spotify ───────────────────────────────────────────────────────────────────
# Tokens are stored on the Pi (data/spotify_token.json) rather than in each
# browser's cookie, so the admin connects the house account once and guests
# can control it without logging in to Spotify themselves.
def _load_spotify_token() -> dict:
    data = load_json("spotify_token")
    return data if isinstance(data, dict) else {}

def _spotify_basic_auth() -> str:
    return base64.b64encode(f"{SPOTIFY_CLIENT_ID}:{SPOTIFY_CLIENT_SECRET}".encode()).decode()

@app.route("/api/spotify/auth")
def spotify_auth():
    scope = "user-read-playback-state user-modify-playback-state user-read-currently-playing playlist-read-private"
    state = secrets.token_hex(16)
    session["spotify_oauth_state"] = state
    params = {"client_id": SPOTIFY_CLIENT_ID, "response_type": "code",
              "redirect_uri": SPOTIFY_REDIRECT_URI, "scope": scope, "state": state}
    return redirect("https://accounts.spotify.com/authorize?" + urllib.parse.urlencode(params))

@app.route("/api/spotify/callback")
def spotify_callback():
    code = request.args.get("code")
    expected_state = session.pop("spotify_oauth_state", None)
    if not code or not expected_state or request.args.get("state") != expected_state:
        telemetry.error("Spotify", "Sign-in failed: " + (request.args.get("error")
                        or "the reply did not match this browser session (open the dashboard at the redirect URI's address)"))
        return redirect("/?error=spotify_auth_failed#media")
    resp = requests.post("https://accounts.spotify.com/api/token",
        headers={"Authorization": f"Basic {_spotify_basic_auth()}", "Content-Type": "application/x-www-form-urlencoded"},
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": SPOTIFY_REDIRECT_URI},
        timeout=10)
    if resp.status_code == 200:
        td = resp.json()
        save_json("spotify_token", {
            "access_token": td["access_token"],
            "refresh_token": td.get("refresh_token"),
            "expires": time.time() + td["expires_in"],
        })
    return redirect("/#media")

def _spotify_token():
    tok = _load_spotify_token()
    if not tok.get("access_token"):
        return None
    if time.time() > tok.get("expires", 0) - 60:
        refresh = tok.get("refresh_token")
        if not refresh:
            return None
        resp = requests.post("https://accounts.spotify.com/api/token",
            headers={"Authorization": f"Basic {_spotify_basic_auth()}", "Content-Type": "application/x-www-form-urlencoded"},
            data={"grant_type": "refresh_token", "refresh_token": refresh}, timeout=10)
        if resp.status_code != 200:
            return None
        td = resp.json()
        tok["access_token"] = td["access_token"]
        tok["expires"] = time.time() + td["expires_in"]
        if td.get("refresh_token"):
            tok["refresh_token"] = td["refresh_token"]
        save_json("spotify_token", tok)
    return tok["access_token"]

@app.route("/api/spotify/current")
def spotify_current():
    token = _spotify_token()
    if not token:
        return jsonify({"authenticated": False})
    resp = requests.get("https://api.spotify.com/v1/me/player",
        headers={"Authorization": f"Bearer {token}"}, timeout=5)
    if resp.status_code == 204:
        return jsonify({"authenticated": True, "playing": False})
    if resp.status_code == 200:
        d = resp.json()
        item = d.get("item") or {}
        imgs = item.get("album", {}).get("images", [])
        return jsonify({
            "authenticated": True, "playing": d.get("is_playing", False),
            "track": item.get("name", ""), "artist": ", ".join(a["name"] for a in item.get("artists", [])),
            "album": item.get("album", {}).get("name", ""), "album_art": imgs[0]["url"] if imgs else "",
            "duration_ms": item.get("duration_ms", 0), "progress_ms": d.get("progress_ms", 0),
            "volume": (d.get("device") or {}).get("volume_percent", 50),
            "shuffle": d.get("shuffle_state", False), "repeat": d.get("repeat_state", "off"),
            "device": (d.get("device") or {}).get("name", ""),
        })
    return jsonify({"authenticated": True, "error": True})

@app.route("/api/spotify/control", methods=["POST"])
def spotify_control():
    token = _spotify_token()
    if not token:
        return jsonify({"error": "Not authenticated"}), 401
    p = request.get_json() or {}
    action = p.get("action")
    h = {"Authorization": f"Bearer {token}"}
    if action == "play":
        requests.put("https://api.spotify.com/v1/me/player/play", headers=h, timeout=5)
    elif action == "pause":
        requests.put("https://api.spotify.com/v1/me/player/pause", headers=h, timeout=5)
    elif action == "next":
        requests.post("https://api.spotify.com/v1/me/player/next", headers=h, timeout=5)
    elif action == "previous":
        requests.post("https://api.spotify.com/v1/me/player/previous", headers=h, timeout=5)
    elif action == "volume":
        vol = max(0, min(100, int(p.get("value", 50))))
        requests.put(f"https://api.spotify.com/v1/me/player/volume?volume_percent={vol}", headers=h, timeout=5)
    elif action == "shuffle":
        requests.put(f"https://api.spotify.com/v1/me/player/shuffle?state={str(p.get('value', False)).lower()}", headers=h, timeout=5)
    elif action == "repeat":
        state = p.get("value", "off")
        if state not in ("off", "track", "context"):
            return jsonify({"error": "Invalid state"}), 400
        requests.put(f"https://api.spotify.com/v1/me/player/repeat?state={state}", headers=h, timeout=5)
    else:
        return jsonify({"error": "Unknown action"}), 400
    return jsonify({"success": True})

# ── Pi-hole ───────────────────────────────────────────────────────────────────
# Pi-hole v6 (2025+) has a REST API at /api with session login; v5 used
# /admin/api.php?auth=<token>. Try v6 first and fall back to v5.
# For v6, set PIHOLE_API_TOKEN to an "app password" (Settings → Web interface / API).
_pihole_sid = {"sid": None}

def _pihole_v6(method: str, path: str, **kw):
    """Call the v6 API, logging in (and retrying once) if needed. Returns a Response or None if not v6."""
    for attempt in range(2):
        headers = {"X-FTL-SID": _pihole_sid["sid"]} if _pihole_sid["sid"] else {}
        r = requests.request(method, f"{PIHOLE_HOST}/api{path}", headers=headers, timeout=5, **kw)
        if r.status_code == 404:
            return None  # not a v6 install
        if r.status_code != 401 or attempt == 1:
            return r
        auth = requests.post(f"{PIHOLE_HOST}/api/auth", json={"password": PIHOLE_API_TOKEN}, timeout=5)
        if auth.status_code != 200:
            return auth
        _pihole_sid["sid"] = (auth.json().get("session") or {}).get("sid")
    return None

@app.route("/api/pihole/status")
def pihole_status():
    try:
        r = _pihole_v6("GET", "/stats/summary")
        if r is not None:
            if r.status_code != 200:
                return jsonify({"available": False, "reason": "auth_failed" if r.status_code == 401 else "error"})
            d = r.json()
            b = _pihole_v6("GET", "/dns/blocking")
            blocking = b.json().get("blocking") if b is not None and b.status_code == 200 else "unknown"
            q = d.get("queries", {})
            return jsonify({"available": True, "status": "enabled" if blocking == "enabled" else "disabled",
                "ads_blocked": q.get("blocked", 0), "ads_percentage": q.get("percent_blocked", 0),
                "queries_today": q.get("total", 0),
                "domains_blocked": d.get("gravity", {}).get("domains_being_blocked", 0)})
        resp = requests.get(f"{PIHOLE_HOST}/admin/api.php?summaryRaw&auth={PIHOLE_API_TOKEN}", timeout=3)
        if resp.status_code == 200:
            d = resp.json()
            return jsonify({"available": True, "status": d.get("status", "unknown"),
                "ads_blocked": d.get("ads_blocked_today", 0), "ads_percentage": d.get("ads_percentage_today", 0),
                "queries_today": d.get("dns_queries_today", 0), "domains_blocked": d.get("domains_being_blocked", 0)})
    except Exception as e:
        telemetry.error("Pi-hole", f"Could not read status: {e}", e)
    return jsonify({"available": False, "reason": "unreachable"})

@app.route("/api/pihole/toggle", methods=["POST"])
def pihole_toggle():
    p = request.get_json() or {}
    action = p.get("action")
    if action not in ("enable", "disable"):
        return jsonify({"error": "Invalid action"}), 400
    try:
        r = _pihole_v6("POST", "/dns/blocking", json={"blocking": action == "enable"})
        if r is None:
            r = requests.get(f"{PIHOLE_HOST}/admin/api.php?{action}&auth={PIHOLE_API_TOKEN}", timeout=5)
        if r.status_code == 200:
            return jsonify({"success": True})
        return jsonify({"error": f"Pi-hole returned {r.status_code}"}), 502
    except Exception as e:
        return jsonify({"error": str(e)}), 502

# ── Weather ───────────────────────────────────────────────────────────────────
@app.route("/api/weather")
def weather():
    lat = request.args.get("lat", "40.7128")
    lon = request.args.get("lon", "-74.0060")
    try:
        resp = requests.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": lat, "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code,apparent_temperature",
            "daily": "temperature_2m_max,temperature_2m_min,weather_code",
            "temperature_unit": "fahrenheit", "wind_speed_unit": "mph", "timezone": "auto", "forecast_days": 5,
        }, timeout=10)
        if resp.status_code == 200:
            return jsonify({"success": True, "data": resp.json()})
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"error": "Failed"}), 500

# ── Network: device map ───────────────────────────────────────────────────────
@app.route("/api/network/devices")
def network_devices():
    devices = []
    try:
        result = subprocess.run(["ip", "neigh", "show"], capture_output=True, text=True, timeout=5)
        for line in result.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[3] == "lladdr":
                ip, mac, state = parts[0], parts[4], parts[-1]
                online = state in ("REACHABLE", "DELAY", "PROBE")
                hostname = ""
                try:
                    h = subprocess.run(["getent", "hosts", ip], capture_output=True, text=True, timeout=1)
                    if h.returncode == 0:
                        cols = h.stdout.split()
                        hostname = cols[1] if len(cols) > 1 else ""
                except Exception:
                    pass
                devices.append({"ip": ip, "mac": mac, "hostname": hostname, "online": online, "state": state})
    except Exception as e:
        telemetry.error("Network", f"Could not list network devices: {e}", e)
    try:
        devices.sort(key=lambda d: [int(x) for x in d["ip"].split(".")])
    except Exception:
        pass
    return jsonify({"devices": devices})

# ── Network: uptime monitors ──────────────────────────────────────────────────
@app.route("/api/network/uptime")
def network_uptime():
    results = []
    for h in load_json("uptime_hosts"):
        host = h.get("host", "")
        if not host:
            continue
        try:
            r = subprocess.run(["ping", "-c", "1", "-W", "1", host], capture_output=True, text=True, timeout=3)
            online = r.returncode == 0
            rtt = None
            if online:
                m = re.search(r"time=([\d.]+)", r.stdout)
                rtt = float(m.group(1)) if m else None
            results.append({"id": h.get("id"), "name": h.get("name", host), "host": host, "online": online, "rtt": rtt})
        except Exception as e:
            telemetry.error("Network", f"Uptime check for {h.get('name', host)} failed: {e}", e)
            results.append({"id": h.get("id"), "name": h.get("name", host), "host": host, "online": False, "rtt": None})
    return jsonify({"hosts": results})

@app.route("/api/network/uptime/hosts", methods=["GET", "POST"])
def uptime_hosts():
    if request.method == "POST":
        p = request.get_json() or {}
        name, host = p.get("name", "").strip(), p.get("host", "").strip()
        if not name or not host:
            return jsonify({"error": "name and host required"}), 400
        if host.startswith("-") or not re.fullmatch(r"[A-Za-z0-9.:\-]+", host):
            return jsonify({"error": "Enter a plain IP address or hostname"}), 400
        hosts = load_json("uptime_hosts")
        hosts.append({"id": str(uuid.uuid4())[:8], "name": name, "host": host})
        save_json("uptime_hosts", hosts)
        return jsonify({"success": True})
    return jsonify({"hosts": load_json("uptime_hosts")})

@app.route("/api/network/uptime/hosts/<host_id>", methods=["DELETE"])
def delete_uptime_host(host_id):
    save_json("uptime_hosts", [h for h in load_json("uptime_hosts") if h.get("id") != host_id])
    return jsonify({"success": True})

# ── Home Assistant unified API ────────────────────────────────────────────────
_HA_SHOW_DOMAINS = {"light", "switch", "climate", "sensor", "binary_sensor",
                    "fan", "cover", "scene", "automation", "input_boolean",
                    "media_player", "lock"}
_HA_HIDE_IDS = {"sun.sun"}
_HA_HIDE_PREFIXES = ("zone.", "persistent_notification.", "update.", "number.",
                     "select.", "text.", "button.", "device_tracker.")

def _ha_headers():
    return {"Authorization": f"Bearer {HA_TOKEN}", "Content-Type": "application/json"}

@app.route("/api/ha/states")
def ha_states():
    if not HA_TOKEN:
        return jsonify({"error": "no_token"})
    try:
        r = requests.get(f"{HOME_ASSISTANT_URL}/api/states",
                         headers=_ha_headers(), timeout=6)
        all_states = r.json()
        filtered = []
        for s in all_states:
            eid = s.get("entity_id", "")
            domain = eid.split(".")[0]
            if domain not in _HA_SHOW_DOMAINS:
                continue
            if eid in _HA_HIDE_IDS:
                continue
            if any(eid.startswith(p) for p in _HA_HIDE_PREFIXES):
                continue
            filtered.append({
                "entity_id":  eid,
                "state":      s.get("state"),
                "attributes": s.get("attributes", {}),
                "last_changed": s.get("last_changed"),
            })
        return jsonify(filtered)
    except Exception as e:
        return jsonify({"error": str(e)}), 503

@app.route("/api/ha/service", methods=["POST"])
def ha_service():
    if not HA_TOKEN:
        return jsonify({"error": "no_token"}), 401
    data = request.json or {}
    domain  = data.get("domain", "")
    service = data.get("service", "")
    payload = data.get("data", {})
    if not domain or not service:
        return jsonify({"error": "missing domain or service"}), 400
    try:
        r = requests.post(
            f"{HOME_ASSISTANT_URL}/api/services/{domain}/{service}",
            headers=_ha_headers(), json=payload, timeout=6,
        )
        return jsonify(r.json() if r.content else {"ok": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 503

# ── Hue Lights ────────────────────────────────────────────────────────────────
@app.route("/api/lights/hue")
def hue_lights():
    if not (HUE_BRIDGE_IP and HUE_USERNAME):
        return jsonify({"available": False, "reason": "not_configured"})
    try:
        resp = requests.get(f"http://{HUE_BRIDGE_IP}/api/{HUE_USERNAME}/lights", timeout=3)
        if resp.status_code == 200:
            lights = resp.json()
            if isinstance(lights, list):
                return jsonify({"available": False, "reason": "auth_error"})
            result = sorted([
                {"id": lid, "name": l["name"], "on": l["state"]["on"],
                 "brightness": l["state"].get("bri", 254), "reachable": l["state"].get("reachable", True),
                 "colormode": l["state"].get("colormode"), "type": l.get("type", "")}
                for lid, l in lights.items()
            ], key=lambda x: x["name"])
            return jsonify({"available": True, "lights": result})
    except Exception:
        pass
    return jsonify({"available": False, "reason": "unreachable"})

@app.route("/api/lights/hue/<light_id>", methods=["PUT"])
def control_hue_light(light_id):
    if not (HUE_BRIDGE_IP and HUE_USERNAME):
        return jsonify({"error": "Not configured"}), 400
    p = request.get_json() or {}
    state = {}
    if "on" in p:
        state["on"] = bool(p["on"])
    if "brightness" in p:
        state["bri"] = max(1, min(254, int(p["brightness"])))
    try:
        requests.put(f"http://{HUE_BRIDGE_IP}/api/{HUE_USERNAME}/lights/{light_id}/state",
            json=state, timeout=3)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/lights/hue/register", methods=["POST"])
def hue_register():
    if not HUE_BRIDGE_IP:
        return jsonify({"error": "Set HUE_BRIDGE_IP in .env first"}), 400
    try:
        resp = requests.post(f"http://{HUE_BRIDGE_IP}/api",
            json={"devicetype": "homemadepi#dashboard"}, timeout=5)
        data = resp.json()
        if isinstance(data, list):
            if data[0].get("success"):
                username = data[0]["success"]["username"]
                return jsonify({"success": True, "username": username})
            if data[0].get("error"):
                return jsonify({"error": data[0]["error"]["description"]}), 400
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    return jsonify({"error": "Unknown error"}), 500

# ── Kasa Smart Plugs ──────────────────────────────────────────────────────────
KASA_USERNAME = os.environ.get("KASA_USERNAME", "")
KASA_PASSWORD = os.environ.get("KASA_PASSWORD", "")

def _kasa_creds() -> dict:
    # Newer Kasa/Tapo firmware needs your TP-Link account login; older plugs ignore it.
    return {"username": KASA_USERNAME, "password": KASA_PASSWORD} if KASA_USERNAME else {}

def _kasa_info(dev) -> dict:
    power = None
    try:
        from kasa import Module
        if Module.Energy in dev.modules:
            power = dev.modules[Module.Energy].current_consumption
    except Exception:
        pass
    return {"ip": dev.host, "name": dev.alias, "on": dev.is_on, "model": dev.model, "power": power}

async def _kasa_close(dev):
    try:
        await dev.disconnect()
    except Exception:
        pass

async def _kasa_devices():
    from kasa import Discover
    devs, seen = [], set()
    found = await Discover.discover(discovery_timeout=3, **_kasa_creds())
    for ip, dev in found.items():
        try:
            await dev.update()
            devs.append(_kasa_info(dev)); seen.add(ip)
        except Exception as e:
            telemetry.error("Kasa", f"Plug at {ip} did not respond properly: {e}", e)
        finally:
            await _kasa_close(dev)
    for ip in KASA_HOSTS:
        if ip in seen:
            continue
        dev = None
        try:
            dev = await Discover.discover_single(ip, discovery_timeout=3, **_kasa_creds())
            if dev:
                await dev.update()
                devs.append(_kasa_info(dev))
        except Exception as e:
            telemetry.error("Kasa", f"Plug at {ip} did not respond properly: {e}", e)
        finally:
            if dev:
                await _kasa_close(dev)
    return sorted(devs, key=lambda d: (d["name"] or "").lower())

async def _kasa_toggle(ip: str, turn_on: bool):
    from kasa import Discover
    dev = await Discover.discover_single(ip, discovery_timeout=3, **_kasa_creds())
    if not dev:
        raise RuntimeError(f"No Kasa device answered at {ip}")
    try:
        await dev.update()
        await (dev.turn_on() if turn_on else dev.turn_off())
    finally:
        await _kasa_close(dev)

@app.route("/api/plugs")
def get_plugs():
    if not KASA_AVAILABLE:
        return jsonify({"available": False, "error": "Run: pip install python-kasa"})
    try:
        with telemetry.track("Kasa", "Find plugs"):
            devices = asyncio.run(_kasa_devices())
        return jsonify({"available": True, "devices": devices})
    except Exception as e:
        return jsonify({"available": False, "error": str(e)})

@app.route("/api/plugs/<path:ip>/toggle", methods=["POST"])
def toggle_plug(ip):
    if not KASA_AVAILABLE:
        return jsonify({"error": "python-kasa not installed"}), 500
    p = request.get_json() or {}
    try:
        with telemetry.track("Kasa", "Switch plug"):
            asyncio.run(_kasa_toggle(ip, bool(p.get("on", True))))
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── Calendar ──────────────────────────────────────────────────────────────────
@app.route("/api/calendar")
def calendar_events():
    if not ICAL_URL:
        return jsonify({"available": False, "reason": "no_url"})
    if not ICAL_AVAILABLE:
        return jsonify({"available": False, "reason": "install_required"})
    try:
        resp = requests.get(ICAL_URL, timeout=10)
        cal = ICalendar.from_ical(resp.content)
        now = datetime.now()
        limit = now + timedelta(days=14)
        events = []
        for comp in cal.walk():
            if comp.name != "VEVENT":
                continue
            dtstart = comp.get("DTSTART")
            if not dtstart:
                continue
            dt = dtstart.dt
            all_day = isinstance(dt, date) and not isinstance(dt, datetime)
            if all_day:
                dt = datetime(dt.year, dt.month, dt.day)
            elif dt.tzinfo:
                dt = dt.astimezone().replace(tzinfo=None)  # to the Pi's local time
            if (dt.date() >= now.date() if all_day else dt >= now) and dt <= limit:
                events.append({
                    "summary": str(comp.get("SUMMARY", "Untitled")),
                    "start": dt.isoformat(),
                    "all_day": all_day,
                    "location": str(comp.get("LOCATION", "")),
                })
        events.sort(key=lambda e: e["start"])
        return jsonify({"available": True, "events": events[:30]})
    except Exception as e:
        telemetry.error("Calendar", f"Could not read the calendar: {e}", e)
        return jsonify({"available": False, "error": str(e)})

# ── Lists ─────────────────────────────────────────────────────────────────────
@app.route("/api/list/<listname>", methods=["GET", "POST"])
def list_items(listname):
    if listname not in ("todo", "grocery"):
        return jsonify({"error": "Unknown list"}), 400
    if request.method == "POST":
        p = request.get_json() or {}
        text = p.get("text", "").strip()
        if not text:
            return jsonify({"error": "text required"}), 400
        items = load_json(listname)
        items.append({"id": str(uuid.uuid4())[:8], "text": text, "done": False,
                      "created": datetime.now().isoformat()})
        save_json(listname, items)
        return jsonify({"success": True})
    return jsonify({"items": load_json(listname)})

@app.route("/api/list/<listname>/<item_id>", methods=["PATCH", "DELETE"])
def modify_list_item(listname, item_id):
    if listname not in ("todo", "grocery"):
        return jsonify({"error": "Unknown list"}), 400
    items = load_json(listname)
    if request.method == "DELETE":
        items = [i for i in items if i["id"] != item_id]
    else:
        p = request.get_json() or {}
        for item in items:
            if item["id"] == item_id:
                if "done" in p:
                    item["done"] = bool(p["done"])
                if "text" in p:
                    item["text"] = p["text"].strip()
    save_json(listname, items)
    return jsonify({"success": True})

# ── AI Chat ───────────────────────────────────────────────────────────────────
_CHAT_TOOLS = [
    {
        "name": "get_devices",
        "description": "List all smart home devices and their current states from Home Assistant. Use this to discover what devices are available before controlling them.",
        "input_schema": {
            "type": "object",
            "properties": {
                "domain": {
                    "type": "string",
                    "description": "Optional: filter by domain — light, switch, climate, humidifier, sensor, fan, cover, scene, automation, media_player, lock"
                }
            }
        }
    },
    {
        "name": "control_device",
        "description": "Turn a device on, off, or toggle it.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "description": "HA entity ID, e.g. light.living_room"},
                "action":    {"type": "string", "enum": ["turn_on", "turn_off", "toggle"]}
            },
            "required": ["entity_id", "action"]
        }
    },
    {
        "name": "set_light",
        "description": "Turn a light on and optionally set brightness and/or color temperature.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id":      {"type": "string"},
                "brightness_pct": {"type": "number", "description": "Brightness 0–100"},
                "color_temp_k":   {"type": "number", "description": "Color temperature in Kelvin 2700–6500"},
                "rgb_color":      {"type": "array", "items": {"type": "number"}, "description": "[R,G,B] each 0–255"}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "set_climate",
        "description": "Set a thermostat's temperature target and/or HVAC mode.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id":  {"type": "string"},
                "temperature": {"type": "number", "description": "Target temperature"},
                "hvac_mode":  {"type": "string", "enum": ["heat", "cool", "auto", "heat_cool", "off"]}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "set_humidifier",
        "description": "Control a humidifier — turn it on/off, set target humidity %, or set a mode.",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "description": "Humidifier entity ID"},
                "action":    {"type": "string", "enum": ["turn_on", "turn_off"], "description": "Optional: power on or off"},
                "humidity":  {"type": "number", "description": "Target humidity percentage 30–80"},
                "mode":      {"type": "string", "description": "Humidifier mode e.g. auto, sleep, low, medium, high"}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "run_scene",
        "description": "Activate a Home Assistant scene (e.g. movie time, good night, wake up).",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "description": "Scene entity ID, e.g. scene.movie_time"}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "get_sensor",
        "description": "Read the current value of a sensor (temperature, humidity, air quality, etc.).",
        "input_schema": {
            "type": "object",
            "properties": {
                "entity_id": {"type": "string", "description": "Sensor entity ID"}
            },
            "required": ["entity_id"]
        }
    },
    {
        "name": "get_weather",
        "description": "Get current outdoor weather conditions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "lat": {"type": "number", "description": "Latitude (optional, defaults to last known)"},
                "lon": {"type": "number", "description": "Longitude (optional)"}
            }
        }
    }
]


def _chat_execute_tool(name: str, inp: dict) -> dict:
    try:
        if name == "get_devices":
            if not HA_TOKEN:
                return {"error": "Home Assistant not configured — set HA_TOKEN in .env"}
            r = requests.get(f"{HOME_ASSISTANT_URL}/api/states", headers=_ha_headers(), timeout=8)
            states = r.json()
            domain_filter = inp.get("domain")
            devices = []
            for s in states:
                eid = s.get("entity_id", "")
                dom = eid.split(".")[0]
                if domain_filter and dom != domain_filter:
                    continue
                if dom not in _HA_SHOW_DOMAINS:
                    continue
                if eid in _HA_HIDE_IDS or any(eid.startswith(p) for p in _HA_HIDE_PREFIXES):
                    continue
                attr = s.get("attributes", {})
                devices.append({
                    "entity_id": eid,
                    "name":   attr.get("friendly_name", eid),
                    "state":  s.get("state"),
                    "domain": dom,
                    "extra":  {k: attr[k] for k in
                               ("brightness", "color_temp", "temperature",
                                "current_temperature", "humidity", "current_humidity",
                                "unit_of_measurement", "hvac_mode", "mode")
                               if k in attr}
                })
            return {"devices": devices[:60]}

        elif name == "control_device":
            if not HA_TOKEN:
                return {"error": "Home Assistant not configured"}
            eid    = inp["entity_id"]
            action = inp["action"]
            dom    = eid.split(".")[0]
            requests.post(f"{HOME_ASSISTANT_URL}/api/services/{dom}/{action}",
                          headers=_ha_headers(), json={"entity_id": eid}, timeout=8)
            return {"success": True, "entity_id": eid, "action": action}

        elif name == "set_light":
            if not HA_TOKEN:
                return {"error": "Home Assistant not configured"}
            eid  = inp["entity_id"]
            data = {"entity_id": eid}
            if "brightness_pct" in inp:
                data["brightness_pct"] = inp["brightness_pct"]
            if "color_temp_k" in inp:
                data["color_temp_kelvin"] = inp["color_temp_k"]
            if "rgb_color" in inp:
                data["rgb_color"] = inp["rgb_color"]
            requests.post(f"{HOME_ASSISTANT_URL}/api/services/light/turn_on",
                          headers=_ha_headers(), json=data, timeout=8)
            return {"success": True, "entity_id": eid}

        elif name == "set_climate":
            if not HA_TOKEN:
                return {"error": "Home Assistant not configured"}
            eid = inp["entity_id"]
            if "hvac_mode" in inp:
                requests.post(f"{HOME_ASSISTANT_URL}/api/services/climate/set_hvac_mode",
                              headers=_ha_headers(),
                              json={"entity_id": eid, "hvac_mode": inp["hvac_mode"]}, timeout=8)
            if "temperature" in inp:
                requests.post(f"{HOME_ASSISTANT_URL}/api/services/climate/set_temperature",
                              headers=_ha_headers(),
                              json={"entity_id": eid, "temperature": inp["temperature"]}, timeout=8)
            return {"success": True, "entity_id": eid}

        elif name == "set_humidifier":
            if not HA_TOKEN:
                return {"error": "Home Assistant not configured"}
            eid = inp["entity_id"]
            if "action" in inp:
                requests.post(f"{HOME_ASSISTANT_URL}/api/services/humidifier/{inp['action']}",
                              headers=_ha_headers(), json={"entity_id": eid}, timeout=8)
            if "humidity" in inp:
                requests.post(f"{HOME_ASSISTANT_URL}/api/services/humidifier/set_humidity",
                              headers=_ha_headers(),
                              json={"entity_id": eid, "humidity": inp["humidity"]}, timeout=8)
            if "mode" in inp:
                requests.post(f"{HOME_ASSISTANT_URL}/api/services/humidifier/set_mode",
                              headers=_ha_headers(),
                              json={"entity_id": eid, "mode": inp["mode"]}, timeout=8)
            return {"success": True, "entity_id": eid}

        elif name == "run_scene":
            if not HA_TOKEN:
                return {"error": "Home Assistant not configured"}
            eid = inp["entity_id"]
            requests.post(f"{HOME_ASSISTANT_URL}/api/services/scene/turn_on",
                          headers=_ha_headers(), json={"entity_id": eid}, timeout=8)
            return {"success": True, "entity_id": eid}

        elif name == "get_sensor":
            if not HA_TOKEN:
                return {"error": "Home Assistant not configured"}
            eid = inp["entity_id"]
            r = requests.get(f"{HOME_ASSISTANT_URL}/api/states/{eid}",
                             headers=_ha_headers(), timeout=8)
            if r.status_code == 200:
                s    = r.json()
                attr = s.get("attributes", {})
                return {
                    "entity_id": eid,
                    "name":  attr.get("friendly_name", eid),
                    "state": s.get("state"),
                    "unit":  attr.get("unit_of_measurement", ""),
                }
            return {"error": f"Entity not found: {eid}"}

        elif name == "get_weather":
            lat = inp.get("lat", 40.7128)
            lon = inp.get("lon", -74.0060)
            r = requests.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": lat, "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code,apparent_temperature",
                "temperature_unit": "fahrenheit", "wind_speed_unit": "mph",
                "timezone": "auto", "forecast_days": 1,
            }, timeout=10)
            if r.status_code == 200:
                d  = r.json()
                cw = d.get("current", {})
                return {
                    "temperature_f":    cw.get("temperature_2m"),
                    "feels_like_f":     cw.get("apparent_temperature"),
                    "humidity_pct":     cw.get("relative_humidity_2m"),
                    "wind_speed_mph":   cw.get("wind_speed_10m"),
                    "weather_code":     cw.get("weather_code"),
                }
            return {"error": "Could not fetch weather"}

        return {"error": f"Unknown tool: {name}"}
    except Exception as exc:
        telemetry.error("AI tools", f"{name} failed: {exc}", exc)
        return {"error": str(exc)}


# ── Chat memory ───────────────────────────────────────────────────────────────
# The API is stateless, so the whole conversation is sent on every call. It is kept
# here, in memory only, with tool calls and results so follow-up questions work.
CHAT_MODEL       = "claude-haiku-5-5"
CHAT_MAX_TURNS   = 10          # once a chat is longer than this...
CHAT_KEEP_TURNS  = 6           # ...only this many recent questions are kept
CHAT_IDLE_SECS   = 12 * 3600
CHAT_MAX_CHATS   = 50
CHAT_MAX_CHARS   = 4000
_chats: dict = {}
_chats_lock = threading.Lock()

def _chat_system(user_name: str) -> str:
    ha_status = "connected" if HA_TOKEN else "not configured (set HA_TOKEN in .env)"
    return (
        f"You are a friendly home assistant AI built into a Raspberry Pi smart-home dashboard. "
        f"The person you are talking to is named {user_name}. "
        "You can control every smart home device via Home Assistant tools. "
        "When asked to control devices, always use the tools — call get_devices first if you do not know the entity IDs. "
        "Tool results from earlier messages may be out of date, so check again before stating what is happening now. "
        "Be concise and warm. Confirm what you did after acting. "
        f"Home Assistant is currently {ha_status}."
    )

def _get_chat(chat_id: str, user_name: str) -> dict:
    now = time.time()
    with _chats_lock:
        for old in [k for k, v in _chats.items() if now - v["used"] > CHAT_IDLE_SECS]:
            del _chats[old]
        if chat_id not in _chats:
            while len(_chats) >= CHAT_MAX_CHATS:
                del _chats[min(_chats, key=lambda k: _chats[k]["used"])]
            # The system prompt is fixed for the whole chat: changing it would invalidate
            # both the prompt cache and the signatures on Claude's thinking blocks.
            _chats[chat_id] = {"system": _chat_system(user_name), "messages": [], "lock": threading.Lock()}
        _chats[chat_id]["used"] = now
        return _chats[chat_id]

def _turn_starts(messages: list) -> list:
    """Indexes of the questions people typed (tool results are also "user" messages, but lists)."""
    return [i for i, m in enumerate(messages) if m["role"] == "user" and isinstance(m["content"], str)]

def _trim_chat(messages: list) -> list:
    """Drop the oldest questions, always whole, so a tool call never loses its result.

    Several go at once so the prompt cache isn't reset on every message. Thinking blocks are
    signed against everything before them, so the ones that remain are removed as well.
    """
    starts = _turn_starts(messages)
    if len(starts) <= CHAT_MAX_TURNS:
        return messages
    kept = []
    for m in messages[starts[-CHAT_KEEP_TURNS]:]:
        if m["role"] == "assistant" and not isinstance(m["content"], str):
            content = [b for b in m["content"] if b.type not in ("thinking", "redacted_thinking")]
            m = {"role": "assistant", "content": content or "(no reply)"}
        kept.append(m)
    return kept

@app.route("/api/chat/<chat_id>", methods=["DELETE"])
def clear_chat(chat_id):
    with _chats_lock:
        _chats.pop(chat_id, None)
    return jsonify({"success": True})

@app.route("/api/chat", methods=["POST"])
def chat():
    if not ANTHROPIC_AVAILABLE:
        return jsonify({"error": "anthropic package not installed — run: pip install anthropic"}), 503
    if not ANTHROPIC_API_KEY:
        return jsonify({"error": "ANTHROPIC_API_KEY not set in .env"}), 503

    body = request.get_json() or {}
    message = str(body.get("message") or "").strip()
    chat_id = str(body.get("chat_id") or "")[:64]
    if not message or not chat_id:
        return jsonify({"error": "No message. Refresh the page if you just updated the dashboard."}), 400
    if len(message) > CHAT_MAX_CHARS:
        return jsonify({"error": f"That message is too long (limit {CHAT_MAX_CHARS:,} characters)."}), 400

    user_name = (body.get("user_name") or DASHBOARD_USER or "there").strip()
    conversation = _get_chat(chat_id, user_name)
    with conversation["lock"]:
        return _run_chat(conversation, message)

def _run_chat(conversation: dict, message: str):
    # Work on a copy and save it only when the reply is complete, so a failed
    # request can't leave the conversation in a state the API would reject.
    messages = _trim_chat(conversation["messages"] + [{"role": "user", "content": message}])
    client = _anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    tool_calls_made = []
    usage = {"calls": 0, "tokens": 0, "cost": 0}

    def answer(save=False, status=200, **result):
        if save:
            conversation["messages"] = messages
        return jsonify({**result, "tool_calls": tool_calls_made, "usage": usage,
                        "remembered": len(_turn_starts(conversation["messages"]))}), status

    for _ in range(10):
        try:
            response = telemetry.ai_call(
                client.messages.create,
                model=CHAT_MODEL,
                max_tokens=4096,
                output_config={"effort": "low"},
                cache_control={"type": "ephemeral"},  # repeated context is billed at a tenth of the price
                system=conversation["system"],
                tools=_CHAT_TOOLS,
                messages=messages,
            )
        except _anthropic.AuthenticationError:
            return answer(status=502, error="Anthropic rejected the API key. Check ANTHROPIC_API_KEY in .env and restart.")
        except _anthropic.RateLimitError:
            return answer(status=503, error="The AI is rate limited right now. Try again in a minute.")
        except _anthropic.APIStatusError as e:
            app.logger.error("Anthropic API error %s: %s", e.status_code, e.message)
            if "credit balance" in str(e.message).lower():
                return answer(status=502, error="Your Anthropic API account is out of credits. Add some under Billing at platform.claude.com.")
            return answer(status=502, error=f"AI request failed ({e.status_code}): {e.message}")
        except _anthropic.APIConnectionError:
            return answer(status=502, error="Couldn't reach Anthropic. Check the internet connection.")

        spent = telemetry.ai_usage(CHAT_MODEL, response.usage)
        usage["calls"] += 1
        usage["tokens"] += spent["tokens_in"] + spent["tokens_out"]
        usage["cost"] += spent["cost"] or 0

        # Keep the reply untouched: thinking blocks are rejected without their signature.
        messages.append({"role": "assistant", "content": response.content})
        if response.stop_reason != "tool_use":
            text = "".join(b.text for b in response.content if b.type == "text").strip()
            if response.stop_reason == "end_turn" and text:
                return answer(save=True, reply=text)
            if response.stop_reason == "max_tokens":
                return answer(error=(text + "\n\n" if text else "") + "(The reply was too long and got cut off.)")
            return answer(error=text or "Claude didn't give an answer to that. Try rephrasing it.")

        tool_results = []
        for block in response.content:
            if block.type == "tool_use":
                result = _chat_execute_tool(block.name, block.input)
                telemetry.record("tool", block.name, service="AI tools", ok=int("error" not in result))
                tool_calls_made.append({"name": block.name, "input": block.input, "result": result})
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result),
                })
        messages.append({"role": "user", "content": tool_results})

    return answer(error="That needed too many steps, so I stopped. Try asking for less at once.")


@app.route("/api/ha/automations")
def ha_automations():
    if not HA_TOKEN:
        return jsonify({"error": "HA_TOKEN not set"}), 503
    r = requests.get(f"{HOME_ASSISTANT_URL}/api/states", headers=_ha_headers(), timeout=8)
    if not r.ok:
        return jsonify({"error": "HA error"}), 502
    autos = [s for s in r.json() if s["entity_id"].startswith("automation.")]
    return jsonify([{
        "entity_id": a["entity_id"],
        "name": a["attributes"].get("friendly_name", a["entity_id"]),
        "state": a["state"],
        "last_triggered": a["attributes"].get("last_triggered"),
    } for a in autos])


@app.route("/api/ha/automations/toggle", methods=["POST"])
def ha_automation_toggle():
    if not HA_TOKEN:
        return jsonify({"error": "HA_TOKEN not set"}), 503
    entity_id = request.json.get("entity_id")
    r = requests.post(f"{HOME_ASSISTANT_URL}/api/services/automation/toggle",
                      headers=_ha_headers(), timeout=8, json={"entity_id": entity_id})
    return jsonify({"ok": r.status_code < 300})


@app.route("/api/ha/automations/delete", methods=["POST"])
def ha_automation_delete():
    if not HA_TOKEN:
        return jsonify({"error": "HA_TOKEN not set"}), 503
    automation_id = request.json.get("automation_id")
    r = requests.delete(f"{HOME_ASSISTANT_URL}/api/config/automation/config/{automation_id}",
                        headers=_ha_headers(), timeout=8)
    return jsonify({"ok": r.status_code < 300})


@app.route("/api/ha/automations/create", methods=["POST"])
def ha_automation_create():
    if not HA_TOKEN:
        return jsonify({"error": "HA_TOKEN not set"}), 503
    body = request.json or {}
    uid = body.get("id") or str(uuid.uuid4())
    automation = {
        "alias": body.get("name", "New Routine"),
        "trigger": body.get("trigger", []),
        "action": body.get("action", []),
    }
    r = requests.post(f"{HOME_ASSISTANT_URL}/api/config/automation/config/{uid}",
                      headers=_ha_headers(), timeout=8, json=automation)
    return jsonify({"ok": r.status_code < 300, "id": uid})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
