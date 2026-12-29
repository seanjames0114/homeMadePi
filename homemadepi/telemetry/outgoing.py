"""Records every HTTP call the dashboard makes with `requests`."""
import time
from urllib.parse import urlparse

import requests

from .recorder import elapsed_ms, error, mark_seen, record

Address = tuple[str, int | None]

_addresses: dict[Address, str] = {}  # (hostname, port) -> service name
_original_request = requests.Session.request
_pihole_configured = False


def install(config) -> None:
    global _pihole_configured
    _pihole_configured = bool(config["PIHOLE_API_TOKEN"])
    _addresses.clear()
    for url, service in ((config["ICAL_URL"], "Calendar"),
                         (config["PIHOLE_HOST"], "Pi-hole"),
                         (config["HOME_ASSISTANT_URL"], "Home Assistant")):
        if url:
            _addresses[_address(url)] = service
    if config["HUE_BRIDGE_IP"]:
        _addresses[_address(f"http://{config['HUE_BRIDGE_IP']}")] = "Philips Hue"
    requests.Session.request = _tracked_request


def untracked_request(method: str, url: str, **kwargs) -> requests.Response:
    """Make a request that Insights doesn't record."""
    with requests.Session() as session:
        return _original_request(session, method, url, **kwargs)


def _address(url: str) -> Address:
    """Host and port, because several services can run on the same machine."""
    parsed = urlparse(url)
    try:
        port = parsed.port
    except ValueError:
        port = None  # a typo in .env shouldn't stop the dashboard from starting
    return parsed.hostname or "", port or (443 if parsed.scheme == "https" else 80)


def _service_for(url: str) -> str:
    address = _address(url)
    if address in _addresses:
        return _addresses[address]
    host = address[0]
    if host.endswith("spotify.com"):
        return "Spotify"
    if host.endswith("open-meteo.com"):
        return "Weather"
    if host.endswith(("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com")):
        return "Phone alerts"
    return host or "Unknown"


def _failure_reason(exc: requests.RequestException) -> str:
    if isinstance(exc, requests.Timeout):
        return "timed out"
    if isinstance(exc, requests.ConnectionError):
        return "could not be reached"
    return f"failed ({type(exc).__name__})"


def _tracked_request(self, method, url, *args, **kwargs):
    parsed = urlparse(str(url))
    service = _service_for(str(url))
    # These addresses are secrets in themselves, so their paths are never stored.
    path = "" if service in ("Calendar", "Phone alerts") else parsed.path
    name, start = f"{method.upper()} {path}".strip(), time.perf_counter()
    # Pi-hole has a default address, so without a token it simply isn't set up.
    optional = service == "Pi-hole" and not _pihole_configured
    try:
        response = _original_request(self, method, url, *args, **kwargs)
    except requests.RequestException as exc:
        if optional:
            mark_seen(exc)
            raise
        record("dependency", name, service=service, ok=0, ms=elapsed_ms(start))
        error(service, f"{service} {_failure_reason(exc)}", exc)
        raise
    # Expected replies while working out the Pi-hole version and signing in.
    probing = service == "Pi-hole" and (response.status_code == 404 or
                                        (response.status_code == 401 and path != "/api/auth"))
    ok = response.status_code < 400 or probing
    if ok or not optional:
        record("dependency", name, service=service, ok=int(ok), status=response.status_code, ms=elapsed_ms(start))
    if not ok and not optional:
        error(service, f"{service} returned {response.status_code} {response.reason or ''}".strip(),
              detail=f"{name}\n\n{response.text[:1500]}", status=response.status_code)
    return response
