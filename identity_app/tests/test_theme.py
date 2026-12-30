"""29-Dec-2026: the person's own appearance is kept centrally: employee ID from the live session only, nothing for an
unknown theme, no row = Classic Light, and an application needs its own client secret."""
import os
import re

import pytest

from tests import world as W


@pytest.fixture
def idc(tmp_path):
    svc, clock, s = W.build(tmp_path / "w")
    c = W.identity_client(svc, s)
    return svc, c, s


def sid_of(svc, emp):
    W_ = svc.db.one("SELECT sid FROM session WHERE emp_id=? ORDER BY created DESC", (emp,))
    return W_["sid"]


def call(c, sid, op, theme="", app="sales", secret=None):
    return c.post("/api/theme", json={"app": app, "secret": secret or W.SECRETS[app], "sid": sid, "op": op, "theme": theme})


def test_no_row_means_classic_and_a_choice_is_kept_per_person(idc):
    svc, c, s = idc
    W.central_sign_in(c, "neha@co.test")
    a = sid_of(svc, "IBI-0002")
    assert call(c, a, "get").json() == {"ok": True, "theme": ""}
    assert call(c, a, "set", "dark").json() == {"ok": True, "theme": "dark"}
    assert call(c, a, "get", app="hr").json()["theme"] == "dark"               # the same look in every portal
    W.central_sign_in(W.identity_client(svc, s), "rahul@co.test")
    b = sid_of(svc, "IBI-0003")
    assert call(c, b, "get").json()["theme"] == ""                              # another person is untouched


def test_restore_deletes_the_row_and_unknown_names_are_refused(idc):
    svc, c, s = idc
    W.central_sign_in(c, "neha@co.test")
    a = sid_of(svc, "IBI-0002")
    call(c, a, "set", "sand")
    assert svc.db.one("SELECT theme FROM person_theme WHERE emp_id='IBI-0002'")["theme"] == "sand"
    assert call(c, a, "set", "neon").json()["ok"] is False
    assert call(c, a, "get").json()["theme"] == "sand"
    assert call(c, a, "set", "").json() == {"ok": True, "theme": ""}
    assert svc.db.one("SELECT theme FROM person_theme WHERE emp_id='IBI-0002'") is None
    call(c, a, "set", "classic")                                                # Classic is stored as no row, too
    assert svc.db.one("SELECT theme FROM person_theme WHERE emp_id='IBI-0002'") is None


def test_needs_the_application_secret_and_a_live_session(idc):
    svc, c, s = idc
    W.central_sign_in(c, "neha@co.test")
    a = sid_of(svc, "IBI-0002")
    assert call(c, a, "set", "dark", secret="wrong").status_code == 403
    assert call(c, "no-such-session", "set", "dark").json()["ok"] is False
    assert svc.db.one("SELECT 1 FROM person_theme") is None


def test_the_shared_theme_file_exists_and_is_light_theme_safe():
    from identity import intellibi_theme as T
    css = T.css()
    assert T.THEMES == ("classic", "sand", "ocean", "forest", "indigo", "rose", "graphite", "dark", "system")
    # Classic Light is the page as it is: every rule in the theme file is scoped to a chosen theme, except the Appearance row
    for sel in re.findall(r"(?m)^([^{]+)\{", css):
        assert sel.startswith("html[data-theme=") or sel.startswith(".ibi-ap"), sel
