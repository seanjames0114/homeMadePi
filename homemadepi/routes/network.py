"""Devices on the network, and the uptime monitor."""
import uuid

from flask import Blueprint, jsonify, request

from ..services import network
from ..storage import load_json, save_json

bp = Blueprint("network", __name__, url_prefix="/api/network")

_HOSTS_FILE = "uptime_hosts"


@bp.get("/devices")
def devices():
    return jsonify({"devices": network.list_devices()})


@bp.get("/uptime")
def uptime():
    return jsonify({"hosts": [network.check_host(entry) for entry in load_json(_HOSTS_FILE) if entry.get("host")]})


@bp.get("/uptime/hosts")
def list_hosts():
    return jsonify({"hosts": load_json(_HOSTS_FILE)})


@bp.post("/uptime/hosts")
def add_host():
    body = request.get_json() or {}
    name, host = body.get("name", "").strip(), body.get("host", "").strip()
    if not name or not host:
        return jsonify({"error": "name and host required"}), 400
    if not network.is_valid_host(host):
        return jsonify({"error": "Enter a plain IP address or hostname"}), 400
    hosts = load_json(_HOSTS_FILE)
    hosts.append({"id": str(uuid.uuid4())[:8], "name": name, "host": host})
    save_json(_HOSTS_FILE, hosts)
    return jsonify({"success": True})


@bp.delete("/uptime/hosts/<host_id>")
def delete_host(host_id):
    save_json(_HOSTS_FILE, [host for host in load_json(_HOSTS_FILE) if host.get("id") != host_id])
    return jsonify({"success": True})
