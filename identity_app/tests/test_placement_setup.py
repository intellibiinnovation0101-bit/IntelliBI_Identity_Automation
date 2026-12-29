"""tools/placement_setup.py: listing PlacementIntel in config.yaml, and tying the CRM's users to employee IDs by company e-mail."""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import placement_setup as P  # noqa: E402

CFG = ('apps:\n  sales:     {name: SalesIntel,      url: "https://crm.intellibi.internal"}\n'
       '  placement: {name: PlacementIntel,  url: "https://placement.intellibi.internal", enabled: false}\nwishes_enabled: true\n')


def test_list_on_changes_only_that_line_keeps_a_copy_and_is_repeatable(tmp_path, capsys):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(CFG, encoding="utf-8", newline="")
    assert P.list_on(str(cfg), apply=False) == 0 and cfg.read_text() == CFG                       # dry run writes nothing
    assert P.list_on(str(cfg), apply=True, backup_root=str(tmp_path)) == 0
    new = cfg.read_text()
    assert new == CFG.replace("enabled: false", "enabled: true") and "placement.intellibi.internal" in new
    import yaml
    assert yaml.safe_load(new)["apps"]["placement"]["enabled"] is True
    capsys.readouterr()
    assert P.list_on(str(cfg), apply=True, backup_root=str(tmp_path)) == 0 and "already listed" in capsys.readouterr().out
    assert any(d.startswith("placement_cfg_pre_") for d in os.listdir(tmp_path / "_to_delete"))


def make_dbs(tmp_path):
    idb = tmp_path / "id.db"
    c = sqlite3.connect(idb)
    c.execute("CREATE TABLE person(emp_id TEXT, name TEXT, email TEXT)")
    c.execute("CREATE TABLE app_access(emp_id TEXT NOT NULL, app TEXT NOT NULL, enabled INTEGER NOT NULL, updated_by TEXT, updated_at INTEGER, PRIMARY KEY(emp_id, app))")
    c.execute("CREATE TABLE audit(ts INTEGER, actor TEXT, emp_id TEXT, action TEXT, detail TEXT, ip TEXT)")
    c.execute("INSERT INTO app_access VALUES('IBI-0001','placement',1,'x',0)")
    c.executemany("INSERT INTO person VALUES(?,?,?)", [("IBI-0001", "IntelliBI Director", "director@co.test"), ("IBI-0006", "Anand Satpute", "Anand@Co.Test"),
                                                       ("IBI-0007", "Twin One", "twin@co.test"), ("IBI-0008", "Twin Two", "twin@co.test")])
    c.commit()
    c.close()
    root = tmp_path / "placement"
    (root / "data").mkdir(parents=True)
    d = sqlite3.connect(root / "data" / "crm.db")
    d.execute("CREATE TABLE users(username TEXT PRIMARY KEY, name TEXT, email TEXT, active INTEGER, employee_id TEXT)")
    d.executemany("INSERT INTO users VALUES(?,?,?,?,?)", [("director", "Director", "DIRECTOR@co.test", 1, None), ("anand", "Anand", "anand@co.test", 1, ""),
                                                          ("twin", "Twin", "twin@co.test", 1, None), ("nomail", "No Mail", "", 1, None),
                                                          ("other", "Other", "other@co.test", 1, None), ("set", "Already", "x@co.test", 1, "IBI-0099")])
    d.commit()
    d.close()
    return str(idb), str(root)


def test_map_users_matches_only_by_exact_email_and_never_overwrites(tmp_path):
    idb, root = make_dbs(tmp_path)
    assert P.map_users(root, idb, apply=False) == 0
    d = sqlite3.connect(os.path.join(root, "data", "crm.db"))
    assert d.execute("SELECT COUNT(*) FROM users WHERE employee_id IS NOT NULL AND employee_id<>''").fetchone()[0] == 1           # dry run changed nothing
    assert P.map_users(root, idb, apply=True) == 0
    got = dict(d.execute("SELECT username, employee_id FROM users").fetchall())
    assert got["director"] == "IBI-0001" and got["anand"] == "IBI-0006"                      # case ignored
    assert got["twin"] is None and got["nomail"] is None and got["other"] is None            # shared / missing / unknown e-mail: left for an administrator
    assert got["set"] == "IBI-0099"                                                         # an existing ID is never touched
    P.map_users(root, idb, apply=True)                                                      # twice: same
    assert dict(d.execute("SELECT username, employee_id FROM users").fetchall()) == got


def test_map_users_waits_for_the_crm_to_be_updated(tmp_path, capsys):
    idb, root = make_dbs(tmp_path)
    d = sqlite3.connect(os.path.join(root, "data", "crm.db"))
    d.execute("ALTER TABLE users DROP COLUMN employee_id")
    d.commit()
    d.close()
    assert P.map_users(root, idb, apply=True) == 1 and "has not been updated" in capsys.readouterr().out


def test_grant_gives_access_only_to_active_crm_users_who_have_an_id_and_changes_nothing_else(tmp_path):
    idb, root = make_dbs(tmp_path)
    d = sqlite3.connect(os.path.join(root, "data", "crm.db"))
    d.execute("UPDATE users SET active=0 WHERE username='anand'")                          # a deactivated CRM user gets nothing
    d.commit()
    P.map_users(root, idb, apply=False, grant=True)
    c = sqlite3.connect(idb)
    assert c.execute("SELECT COUNT(*) FROM app_access").fetchone()[0] == 1                 # dry run: nothing written
    P.map_users(root, idb, apply=True, grant=True)
    on = {r[0] for r in c.execute("SELECT emp_id FROM app_access WHERE app='placement' AND enabled=1")}
    assert on == {"IBI-0001"}                                                              # the Director already had it; Anand is inactive; IBI-0099 is not a person here
    d.execute("UPDATE users SET active=1 WHERE username='anand'")
    d.commit()
    P.map_users(root, idb, apply=True, grant=True)
    on = {r[0] for r in c.execute("SELECT emp_id FROM app_access WHERE app='placement' AND enabled=1")}
    assert on == {"IBI-0001", "IBI-0006"}
    assert c.execute("SELECT actor, action FROM audit").fetchall() == [("placement_setup", "access.granted")]
