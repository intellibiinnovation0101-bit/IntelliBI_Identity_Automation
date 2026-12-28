"""The sign-in standard for a new application (PlacementIntel is the first): templates/minimal_app.py is run against the real
identity service. The same behaviours are what any application has to show — see docs/NEW_APPLICATION_STANDARD.md."""
import base64
import json
import os
import sys

import pytest
from conftest import PW, SECRETS
from fastapi.testclient import TestClient

from identity.sso_client import SSOConfig
from world import browser_open, central_sign_in, identity_client, identity_poster, logout_token

_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_HERE, "templates"))
sys.path.insert(0, os.path.join(_HERE, "identity"))          # a new application keeps sso_client.py / sso_switcher.py next to its own code
import minimal_app  # noqa: E402


def claims(tok):
    b = tok[len("ibi1."):].split(".")[0]
    return json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))


@pytest.fixture
def world(env):
    svc, clock, s = env
    s.apps["placement"].enabled = True
    s.apps["placement"].url = "http://placement.test"
    svc.set_access("t", "IBI-0001", "placement", True)
    svc.set_access("t", "IBI-0006", "placement", True)               # Anand: HR + Placement
    idc = identity_client(svc, s)

    def make(mode="shadow", break_glass=False):
        cfg = SSOConfig(enabled=True, app="placement", identity_url="http://id.test", public_key=svc.public_pem, secret=SECRETS["placement"],
                        secure_cookie=False, mode=mode, break_glass=break_glass)
        users = {"IBI-0001": {"name": "Intellibi Director", "email": "director@local.test", "password": "local-pw"},
                 "IBI-0006": {"name": "Anand Satpute", "email": "anand@local.test"}}
        app = minimal_app.create(cfg, users)
        app.state.sso._post = identity_poster(idc)
        app.state.sso.now = clock
        return svc, clock, idc, app, lambda: TestClient(app, base_url="http://placement.test", follow_redirects=False)
    return make


def test_the_four_applications_in_the_fixed_order_and_placement_last(world):
    svc, clock, idc, app, browser = world()
    central_sign_in(idc, "director@co.test")
    b = browser()
    assert browser_open(idc, b, "placement").status_code == 302
    d = b.get("/sso/apps").json()
    assert [a["key"] for a in d["apps"]] == ["sales", "hr", "ops", "placement"] and d["active"] == "placement"
    assert b.get("/api/me").json()["name"] == "Intellibi Director"
    assert "/sso/switcher.js" in b.get("/").text and "brand" in b.get("/").text and "bnm" in b.get("/").text


def test_only_people_who_hold_placementintel_get_in(world):
    svc, clock, idc, app, browser = world()
    for mail, ok in (("anand@co.test", True), ("harish@co.test", False), ("rahul@co.test", False)):
        central_sign_in(idc, mail)
        b = browser()
        r = browser_open(idc, b, "placement")
        assert (r.status_code == 302) is ok, mail
        assert (b.get("/api/me").status_code == 200) is ok, mail


def test_enforce_break_glass_and_one_logout(world):
    svc, clock, idc, app, browser = world(mode="enforce", break_glass=False)
    assert browser().post("/api/login", json={"email": "director@local.test", "password": "local-pw"}).status_code == 403
    central_sign_in(idc, "anand@co.test")
    b = browser()
    browser_open(idc, b, "placement")
    ident = claims(b.cookies.get("ibi_sso"))
    assert b.get("/api/me").status_code == 200
    assert browser().post("/sso/backchannel-logout", json={"token": "forged"}).status_code == 400
    assert browser().post("/sso/backchannel-logout", json={"token": logout_token(svc, "placement", ident["sub"], ident["sid"])}).status_code == 200
    assert b.get("/api/me").status_code == 401
    assert b.post("/api/logout").json()["sso_logout"] in ("", "/sso/logout")
    svc2, clock2, idc2, app2, browser2 = world(mode="enforce", break_glass=True)
    c = browser2()
    assert c.post("/api/login", json={"email": "director@local.test", "password": "local-pw"}).status_code == 200 and c.get("/api/me").status_code == 200
