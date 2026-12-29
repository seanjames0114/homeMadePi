"""TP-Link Kasa smart plugs, controlled directly over the local network."""
import asyncio

from flask import current_app

from .. import telemetry

try:
    from kasa import Discover, Module
    AVAILABLE = True
except ImportError:
    AVAILABLE = False

_DISCOVERY_SECS = 3


def list_plugs() -> list[dict]:
    with telemetry.track("Kasa", "Find plugs"):
        return asyncio.run(_find_plugs())


def switch_plug(ip: str, on: bool) -> None:
    with telemetry.track("Kasa", "Switch plug"):
        asyncio.run(_switch(ip, on))


def _credentials() -> dict:
    # Newer Kasa/Tapo firmware needs your TP-Link account login; older plugs ignore it.
    config = current_app.config
    if not config["KASA_USERNAME"]:
        return {}
    return {"username": config["KASA_USERNAME"], "password": config["KASA_PASSWORD"]}


def _describe(device) -> dict:
    power = None
    try:
        if Module.Energy in device.modules:
            power = device.modules[Module.Energy].current_consumption
    except Exception:
        pass
    return {"ip": device.host, "name": device.alias, "on": device.is_on, "model": device.model, "power": power}


async def _connect(ip: str):
    return await Discover.discover_single(ip, discovery_timeout=_DISCOVERY_SECS, **_credentials())


async def _close(device) -> None:
    try:
        await device.disconnect()
    except Exception:
        pass


async def _find_plugs() -> list[dict]:
    """Plugs that answer a broadcast, plus any in KASA_HOSTS that didn't."""
    plugs = {}
    found = await Discover.discover(discovery_timeout=_DISCOVERY_SECS, **_credentials())
    for ip, device in found.items():
        await _read_plug(ip, device, plugs)
    for ip in current_app.config["KASA_HOSTS"]:
        if ip not in plugs:
            await _read_plug(ip, None, plugs)
    return sorted(plugs.values(), key=lambda plug: (plug["name"] or "").lower())


async def _read_plug(ip: str, device, plugs: dict) -> None:
    """Add one plug's details to `plugs`, connecting to it first if it wasn't discovered."""
    try:
        device = device or await _connect(ip)
        if device:
            await device.update()
            plugs[ip] = _describe(device)
    except Exception as e:
        telemetry.error("Kasa", f"Plug at {ip} did not respond properly: {e}", e)
    finally:
        if device:
            await _close(device)


async def _switch(ip: str, on: bool) -> None:
    device = await _connect(ip)
    if not device:
        raise RuntimeError(f"No Kasa device answered at {ip}")
    try:
        await device.update()
        await (device.turn_on() if on else device.turn_off())
    finally:
        await _close(device)
