import pytest
from deltalake import DeltaTable

from conftest import FakeResponse


def setting(name, enabled=True, groups=None, title=None, group="G", props=None):
    s = {"settingName": name, "title": title or name, "enabled": enabled,
         "canSpecifySecurityGroups": True, "tenantSettingGroup": group}
    if groups is not None:
        s["enabledSecurityGroups"] = [{"graphId": gid, "name": n} for gid, n in groups]
    if props is not None:
        s["properties"] = props
    return s


def changes(run_monitor):
    path = run_monitor.tables / "silver" / "fabric_tenant_settings_changes"
    return DeltaTable(str(path)).to_pyarrow_dataset().to_table().to_pylist()


def test_first_run_is_baseline_without_alerts(run_monitor):
    out = run_monitor([setting("A"), setting("B", enabled=False)])
    assert out["is_baseline"] is True
    assert out["alert_count"] == 0
    assert out["email_html"] == ""
    rows = changes(run_monitor)
    assert {r["change_type"] for r in rows} == {"ADDED"}
    assert all(r["is_baseline"] for r in rows)


def test_no_change_means_no_alert(run_monitor):
    run_monitor([setting("A")])
    out = run_monitor([setting("A")])
    assert out["alert_count"] == 0 and out["change_count"] == 0


def test_group_order_and_rename_are_not_changes(run_monitor):
    run_monitor([setting("A", groups=[("2", "x"), ("1", "y")])])
    out = run_monitor([setting("A", groups=[("1", "renamed"), ("2", "x")])])
    assert out["change_count"] == 0


def test_new_setting_enabled_for_whole_org_is_high(run_monitor):
    run_monitor([setting("A")])
    out = run_monitor([setting("A"), setting("NewFeature", title="New <b>feature</b>")])
    assert out["alert_count"] == 1 and out["high_count"] == 1
    assert "1 HIGH" in out["email_subject"]
    assert "New &lt;b&gt;feature&lt;/b&gt;" in out["email_html"]


def test_new_setting_scoped_to_groups_is_medium(run_monitor):
    run_monitor([setting("A")])
    run_monitor([setting("A"), setting("Scoped", groups=[("g1", "Pilot")])])
    added = [r for r in changes(run_monitor) if not r["is_baseline"]]
    assert added[0]["severity"] == "MEDIUM"


def test_enabling_for_whole_org_is_high(run_monitor):
    run_monitor([setting("A", enabled=False)])
    out = run_monitor([setting("A", enabled=True)])
    row = [r for r in changes(run_monitor) if not r["is_baseline"]][0]
    assert row["severity"] == "HIGH" and row["changed_fields"] == "enabled"
    assert (row["old_enabled"], row["new_enabled"]) == (False, True)
    assert out["high_count"] == 1


def test_property_change_is_medium(run_monitor):
    run_monitor([setting("A", props=[{"name": "p", "type": "Integer", "value": "1"}])])
    run_monitor([setting("A", props=[{"name": "p", "type": "Integer", "value": "2"}])])
    row = [r for r in changes(run_monitor) if not r["is_baseline"]][0]
    assert row["severity"] == "MEDIUM" and row["changed_fields"] == "properties"


def test_title_only_change_is_low_and_can_be_filtered(run_monitor):
    run_monitor([setting("A", title="Old")])
    out = run_monitor([setting("A", title="New")], MIN_ALERT_SEVERITY="MEDIUM")
    assert out["change_count"] == 1 and out["alert_count"] == 0
    assert [r["severity"] for r in changes(run_monitor) if not r["is_baseline"]] == ["LOW"]


def test_removed_setting(run_monitor):
    run_monitor([setting("A"), setting("B")])
    run_monitor([setting("A")])
    row = [r for r in changes(run_monitor) if not r["is_baseline"]][0]
    assert row["change_type"] == "REMOVED" and row["setting_name"] == "B"


def test_first_seen_and_last_changed(run_monitor):
    run_monitor([setting("A"), setting("B")])
    run_monitor([setting("A"), setting("B", enabled=False)])
    path = run_monitor.tables / "silver" / "fabric_tenant_settings_current"
    rows = {r["setting_name"]: r for r in DeltaTable(str(path)).to_pyarrow_dataset().to_table().to_pylist()}
    assert rows["A"]["last_changed_ts"] == rows["A"]["first_seen_ts"]
    assert rows["B"]["last_changed_ts"] > rows["B"]["first_seen_ts"]


def test_empty_response_fails_instead_of_removing_everything(run_monitor):
    run_monitor([setting("A")])
    with pytest.raises(RuntimeError, match="0 tenant settings"):
        run_monitor([])


def test_follows_continuation_token(fabric, run_monitor, tmp_path):
    from conftest import run_notebook
    fabric.pages = [{"value": [setting("A")], "continuationToken": "1"}, {"value": [setting("B")]}]
    out = run_notebook("NB_Tenant_Settings_Monitor.ipynb", {"TABLES_ROOT": str(tmp_path / "T")})
    assert out["setting_count"] == 2
    assert fabric.get_calls == [None, {"continuationToken": "1"}]


def test_retries_on_429(fabric, tmp_path):
    from conftest import run_notebook
    fabric.responses = [FakeResponse(429, {}, {"Retry-After": "1"}), FakeResponse(200, {"value": [setting("A")]})]
    out = run_notebook("NB_Tenant_Settings_Monitor.ipynb", {"TABLES_ROOT": str(tmp_path / "T")})
    assert out["setting_count"] == 1


def test_non_schema_lakehouse_layout(run_monitor):
    run_monitor([setting("A")], SCHEMA_ENABLED_LAKEHOUSE=False)
    assert (run_monitor.tables / "fabric_tenant_settings_current" / "_delta_log").exists()


def test_invalid_min_severity(run_monitor):
    with pytest.raises(ValueError):
        run_monitor([setting("A")], MIN_ALERT_SEVERITY="CRITICAL")
