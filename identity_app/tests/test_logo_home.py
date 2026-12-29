"""29-Dec-2026: on the identity pages the IntelliBI logo at the top left opens Home ("Your applications"); the sign-in
and set-your-password pages keep the plain logo (a person who is not signed in has no Home yet)."""
import re

from world import central_sign_in, identity_client

HOME_LOGO = re.compile(r'<div class="top"><a href="/" title="Home" aria-label="IntelliBI: Home"[^>]*><img src="[^"]+" alt="IntelliBI"></a>')


def test_the_logo_opens_home_on_every_signed_in_page(env):
    svc, _clock, s = env
    idc = identity_client(svc, s)
    central_sign_in(idc, "director@co.test")                     # the identity administrator sees every page
    for path, words in (("/", "Your applications"), ("/account", "Change password"), ("/admin", "Identity"), ("/admin/cards", "Identity")):
        r = idc.get(path)
        assert r.status_code == 200 and words in r.text, path
        assert len(HOME_LOGO.findall(r.text)) == 1, path
        assert r.text.count('alt="IntelliBI"') == 1, path        # one logo, and it is the link
    home = idc.get("/")                                          # where the link leads: the list of applications
    assert home.status_code == 200 and "Your applications" in home.text


def test_staff_pages_too_and_the_sign_in_pages_keep_the_plain_logo(env):
    svc, _clock, s = env
    idc = identity_client(svc, s)
    for path in ("/login", "/setup?token=" + svc.issue_setup("IBI-0001", "IBI-0002")):      # a test link, used here only
        r = idc.get(path)
        assert r.status_code == 200 and r.text.count('alt="IntelliBI"') == 1, path.split("?")[0]
        assert 'aria-label="IntelliBI: Home"' not in r.text and '<a href="/" title="Home"' not in r.text, path.split("?")[0]
    central_sign_in(idc, "neha@co.test")
    for path in ("/", "/account"):
        assert len(HOME_LOGO.findall(idc.get(path).text)) == 1, path
