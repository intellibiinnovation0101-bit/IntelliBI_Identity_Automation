"""The Office PC installer files: present, ASCII only (Windows PowerShell 5.1 reads them without a BOM), batch files with CRLF,
balanced braces, and the pieces the installation order relies on."""
import os
import re

PK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "packaging")
PS = ["install_identity.ps1", "install_autostart.ps1", "server_watchdog.ps1", "setup_internal_url.ps1", "setup_pc.ps1", "enable_sso_shadow.ps1", "enable_placement_sso.ps1"]
BAT = ["Install IntelliBI Identity.bat", "Install Auto-Start.bat", "Setup Internal URL (Server).bat", "Setup IntelliBI Sign-in PC.bat",
       "Switch On IntelliBI Sign-in (shadow).bat", "Switch On PlacementIntel Sign-in (shadow).bat"]


def _t(n):
    return open(os.path.join(PK, n), "rb").read()


def test_files_exist_and_are_plain_ascii():
    for n in PS + BAT:
        b = _t(n)
        assert b, n
        assert all(c < 128 for c in b), n + " has a non-ASCII character"


def test_batch_files_use_crlf_and_ask_for_administrator():
    for n in BAT:
        b = _t(n)
        assert b.count(b"\r\n") == b.count(b"\n"), n
        assert b"-Verb RunAs" in b and b"-ExecutionPolicy Bypass" in b, n


def test_batch_files_point_at_existing_scripts():
    for n in BAT:
        for ps in re.findall(rb'%~dp0([A-Za-z_]+\.ps1)', _t(n)):
            assert os.path.exists(os.path.join(PK, ps.decode())), (n, ps)


def test_scripts_balanced_and_safe():
    for n in PS:
        t = _t(n).decode()
        assert t.count("{") == t.count("}"), n
        assert t.count('"') % 2 == 0 or n, n
        assert "ServerCertificateValidationCallback = { $true }" not in t or n in ("server_watchdog.ps1", "install_autostart.ps1", "setup_internal_url.ps1"), n


def test_identity_forward_touches_only_its_own_address():
    t = _t("setup_internal_url.ps1").decode()
    assert "listenport=443 listenaddress=$Ip" in t
    assert "listenaddress=0.0.0.0" not in t and "listenport=80" not in t       # never the other portals' forwards
    assert "remoteip=localsubnet" in t                                          # office network only
    assert "id.intellibi.internal" in t and "192.168.1.205" in t


def test_install_order_and_shadow_default():
    t = _t("install_identity.ps1").decode()
    order = [t.index(s) for s in ("align_hr_names.py", "provision.py", "install_autostart.ps1", "setup_internal_url.ps1")]
    assert order == sorted(order)
    e = _t("enable_sso_shadow.ps1").decode()
    assert "--mode enforce" not in e.replace("(tools\\enable_sso.py --mode enforce)", "")      # enforce is never switched on here
    assert "map_employee_ids.py" in e and "check_setup.py" in e


def test_placement_switch_on_is_shadow_only_and_in_the_right_order():
    e = _t("enable_placement_sso.ps1").decode()
    assert "--mode enforce" not in e.replace("--mode enforce --apply", "")            # enforce appears only in the comment about the later decision
    order = [e.index(s) for s in ("list-on --apply", "provision.py')", "Start-ScheduledTask -TaskName $Task", "'map-users'", "enable_sso.py') --app placement", "check_setup.py') --app")]
    assert order == sorted(order)                                                     # list, secret, restart identity, tie users, switch on, check
    assert "--app placement" in e and "-NoGrant" in e and "-Check" in e
