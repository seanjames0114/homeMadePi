"""Checks that templates, scripts and styles fit together. They don't run the JavaScript."""
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parent.parent / "homemadepi"
STATIC = PACKAGE / "static"
SCRIPTS = sorted((STATIC / "js").rglob("*.js"))


@pytest.mark.parametrize("settings", [{}, {"HA_TOKEN": "t", "ANTHROPIC_API_KEY": "k"}])
@pytest.mark.parametrize("role", ["admin", "guest"])
def test_page_renders(make_app, sign_in, settings, role):
    html = sign_in(make_app(**settings), role).get("/").get_data(as_text=True)
    assert ('id="page-insights"' in html) == (role == "admin")
    assert "admin-password" not in html


def test_modules_are_served_as_javascript(make_app):
    response = make_app().test_client().get("/static/js/main.js")
    assert response.mimetype == "text/javascript"  # browsers refuse modules served as anything else


def test_every_action_in_the_html_is_registered():
    sources = [path.read_text(encoding="utf-8") for path in [*SCRIPTS, *(PACKAGE / "templates").rglob("*.html")]]
    used = {name for text in sources for name in re.findall(r'data-on-(?:click|change|input|submit)="(\w+)"', text)}
    used.discard("refresh")  # the example in actions.js
    registered = " ".join(block for text in sources for block in re.findall(r"registerActions\(\{(.*?)\}\)", text, re.S))
    assert used and {name for name in used if not re.search(rf"\b{name}\b", registered)} == set()


def test_imports_point_to_real_files():
    for script in SCRIPTS:
        for target in re.findall(r"(?:from|import) '(\..+?)'", script.read_text(encoding="utf-8")):
            assert (script.parent / target).is_file(), f"{script.name} imports {target}"
    for target in re.findall(r'url\("(.+?)"\)', (STATIC / "css/main.css").read_text(encoding="utf-8")):
        assert (STATIC / "css" / target).is_file(), target
