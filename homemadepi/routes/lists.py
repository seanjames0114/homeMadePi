"""Shared to-do and grocery lists."""
import uuid
from datetime import datetime

from flask import Blueprint, jsonify, request

from ..storage import load_json, save_json

bp = Blueprint("lists", __name__, url_prefix="/api/list/<listname>")

LIST_NAMES = ("todo", "grocery")


@bp.before_request
def _check_list_name():
    if request.view_args["listname"] not in LIST_NAMES:
        return jsonify({"error": "Unknown list"}), 400
    return None


@bp.get("")
def items(listname):
    return jsonify({"items": load_json(listname)})


@bp.post("")
def add_item(listname):
    text = (request.get_json() or {}).get("text", "").strip()
    if not text:
        return jsonify({"error": "text required"}), 400
    saved = load_json(listname)
    saved.append({"id": str(uuid.uuid4())[:8], "text": text, "done": False,
                  "created": datetime.now().isoformat()})
    save_json(listname, saved)
    return jsonify({"success": True})


@bp.patch("/<item_id>")
def update_item(listname, item_id):
    body = request.get_json() or {}
    saved = load_json(listname)
    for item in saved:
        if item["id"] == item_id:
            if "done" in body:
                item["done"] = bool(body["done"])
            if "text" in body:
                item["text"] = body["text"].strip()
    save_json(listname, saved)
    return jsonify({"success": True})


@bp.delete("/<item_id>")
def delete_item(listname, item_id):
    save_json(listname, [item for item in load_json(listname) if item["id"] != item_id])
    return jsonify({"success": True})
