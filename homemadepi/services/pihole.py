"""Pi-hole ad blocker.

Pi-hole v6 (2025+) has a REST API at /api with session login; v5 used
/admin/api.php?auth=<token>. v6 is tried first, falling back to v5.
For v6, PIHOLE_API_TOKEN is an "app password" (Settings → Web interface / API).
"""
import requests
from flask import current_app

_session_id: str | None = None


def sign_out() -> None:
    """Forget the session, after the address or password changed."""
    global _session_id
    _session_id = None


def _v6_request(method: str, path: str, **kwargs) -> requests.Response | None:
    """Call the v6 API, signing in and retrying once if needed. None if this isn't v6."""
    global _session_id
    host = current_app.config["PIHOLE_HOST"]
    for attempt in range(2):
        headers = {"X-FTL-SID": _session_id} if _session_id else {}
        response = requests.request(method, f"{host}/api{path}", headers=headers, timeout=5, **kwargs)
        if response.status_code == 404:
            return None
        if response.status_code != 401 or attempt == 1:
            return response
        auth = requests.post(f"{host}/api/auth",
                             json={"password": current_app.config["PIHOLE_API_TOKEN"]}, timeout=5)
        if auth.status_code != 200:
            return auth
        _session_id = (auth.json().get("session") or {}).get("sid")
    return None


def _v5_request(command: str, timeout: int) -> requests.Response:
    config = current_app.config
    return requests.get(f"{config['PIHOLE_HOST']}/admin/api.php?{command}&auth={config['PIHOLE_API_TOKEN']}",
                        timeout=timeout)


def get_status() -> dict:
    summary = _v6_request("GET", "/stats/summary")
    if summary is not None:
        return _v6_status(summary)
    response = _v5_request("summaryRaw", timeout=3)
    if response.status_code != 200:
        return {"available": False, "reason": "unreachable"}
    data = response.json()
    return {
        "available": True,
        "status": data.get("status", "unknown"),
        "ads_blocked": data.get("ads_blocked_today", 0),
        "ads_percentage": data.get("ads_percentage_today", 0),
        "queries_today": data.get("dns_queries_today", 0),
        "domains_blocked": data.get("domains_being_blocked", 0),
    }


def _v6_status(summary: requests.Response) -> dict:
    if summary.status_code != 200:
        return {"available": False, "reason": "auth_failed" if summary.status_code == 401 else "error"}
    data = summary.json()
    blocking = _v6_request("GET", "/dns/blocking")
    enabled = (blocking is not None and blocking.status_code == 200
               and blocking.json().get("blocking") == "enabled")
    queries = data.get("queries", {})
    return {
        "available": True,
        "status": "enabled" if enabled else "disabled",
        "ads_blocked": queries.get("blocked", 0),
        "ads_percentage": queries.get("percent_blocked", 0),
        "queries_today": queries.get("total", 0),
        "domains_blocked": data.get("gravity", {}).get("domains_being_blocked", 0),
    }


def set_blocking(enabled: bool) -> requests.Response:
    response = _v6_request("POST", "/dns/blocking", json={"blocking": enabled})
    if response is None:
        response = _v5_request("enable" if enabled else "disable", timeout=5)
    return response
