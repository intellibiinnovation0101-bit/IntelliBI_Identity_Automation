"""29-Dec-2026: the staff PC set-up adds EVERY IntelliBI name in one run (before, only id.intellibi.internal, and a PC
that had never had HRIntel's own set-up answered DNS_PROBE_FINISHED_NXDOMAIN for hr.intellibi.internal).

The behaviour part runs the script's own functions in PowerShell against throw-away hosts files (tests/setup_pc_checks.ps1):
nothing of the machine is touched, no administrator needed. It is skipped where no PowerShell is installed."""
import datetime
import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
PK = os.path.join(APP, "packaging")
KIT = os.path.join(os.path.dirname(APP), "staff_pc_setup")          # the folder that is carried to a staff PC
NAMES = {"id.intellibi.internal": "192.168.1.205", "hr.intellibi.internal": "192.168.1.204",
         "crm.intellibi.internal": "192.168.1.202", "ops.intellibi.internal": "192.168.1.203"}


def _script():
    return open(os.path.join(PK, "setup_pc.ps1"), "rb").read().decode("ascii")


def test_every_intellibi_name_is_set_with_the_address_of_its_own_setup():
    t = _script()
    for name, ip in NAMES.items():
        assert "'%s'" % name in t and "'%s'" % ip in t, name
    # the same comment as each portal's own PC set-up writes, so their -Remove and re-run keep working on these lines
    for tag in ("# IntelliBI Identity", "# IntelliBI HRIntel", "# IntelliBI Sales CRM", "# IntelliBI OperationsIntel"):
        assert tag in t, tag


def test_addresses_match_the_other_portals_own_pc_setup_where_they_are_on_this_machine():
    root = os.path.dirname(os.path.dirname(APP))                   # the folder that holds the IntelliBI_*_Automation folders
    own = {"hr.intellibi.internal": ("IntelliBI_HR_Automation", "hrintel_app", "packaging", "setup_hr_pc.ps1"),
           "ops.intellibi.internal": ("IntelliBI_Operations_Automation", "operations_app", "packaging", "setup_ops_pc.ps1"),
           "crm.intellibi.internal": ("IntelliBI_Sales_Automation", "counsellor_app", "packaging", "setup_counsellor_pc.ps1")}
    for name, parts in own.items():
        p = os.path.join(root, *parts)
        if not os.path.exists(p):                                   # the Office PC / a fresh clone has only this repository
            continue
        other = open(p, "rb").read().decode("ascii", "replace")
        assert "$DefaultIP = '%s'" % NAMES[name] in other, (name, "its own set-up now uses another address")
        assert "'%s'" % name in other, name


def test_a_name_already_on_the_pc_is_left_alone_and_nothing_weakens_the_certificate_check():
    t = _script()
    assert "already there, left as it is" in t
    assert "AppendAllText" in t                                     # missing names are appended; the file is not rewritten
    assert "ServerCertificateValidationCallback" not in t and "SkipCertificateCheck" not in t
    assert "Cert:\\LocalMachine\\Root" in t and "IntelliBI Internal Root CA" in t


def test_the_folder_carried_to_staff_pcs_holds_the_same_script():
    if not os.path.isdir(KIT):
        pytest.skip("staff_pc_setup is not beside identity_app here")
    for n in ("setup_pc.ps1", "Setup IntelliBI Sign-in PC.bat"):
        assert open(os.path.join(KIT, n), "rb").read() == open(os.path.join(PK, n), "rb").read(), n
    assert os.path.exists(os.path.join(KIT, "intellibi_root_ca.crt"))
    readme = open(os.path.join(KIT, "README.txt"), "rb").read().decode("ascii")
    for name in NAMES:
        assert name in readme, name


def _test_root_ca(path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "IntelliBI Internal Root CA"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "IntelliBI test")])
    now = datetime.datetime(2026, 1, 1)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=3650)).sign(key, hashes.SHA256()))
    with open(path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))


def test_behaviour_against_throw_away_hosts_files(tmp_path):
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        pytest.skip("no PowerShell on this machine")
    _test_root_ca(str(tmp_path / "intellibi_root_ca.crt"))
    env = dict(os.environ, DOTNET_SYSTEM_GLOBALIZATION_INVARIANT="1")
    r = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", os.path.join(HERE, "setup_pc_checks.ps1"),
                        "-Script", os.path.join(PK, "setup_pc.ps1"), "-Work", str(tmp_path)],
                       capture_output=True, text=True, timeout=300, env=env)
    out = (r.stdout or "") + (r.stderr or "")
    assert r.returncode == 0 and "RESULT:" in out and " 0 failed" in out, out[-3000:]
