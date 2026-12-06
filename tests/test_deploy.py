import base64
import json

from conftest import run_notebook

BASE = {"WORKSPACE_ID": "ws-id"}


def deployed_pipeline(api):
    for method, url, body in api.calls:
        if method == "POST" and (url.endswith("/items") or url.endswith("/updateDefinition")):
            part = body["definition"]["parts"][0]
            return json.loads(base64.b64decode(part["payload"]))
    raise AssertionError("no pipeline definition was posted")


def names(activities):
    return [a["name"] for a in activities]


def test_creates_pipeline_and_schedule_without_email(fabric_api):
    run_notebook("NB_Deploy_Tenant_Settings_Pipeline.ipynb", BASE)
    acts = deployed_pipeline(fabric_api)["properties"]["activities"]
    assert names(acts) == ["NB_Tenant_Settings_Monitor", "Set exit_value", "If alerts",
                           "Set failure_message", "Fail pipeline"]
    assert acts[0]["typeProperties"]["notebookId"] == "nb-id"
    assert acts[0]["typeProperties"]["parameters"]["SCHEMA_ENABLED_LAKEHOUSE"]["type"] == "bool"
    assert acts[-1]["dependsOn"][0]["activity"] == "Set failure_message"
    assert len(fabric_api.schedules) == 1


def test_email_activities_when_connection_given(fabric_api):
    run_notebook("NB_Deploy_Tenant_Settings_Pipeline.ipynb",
                 {**BASE, "OUTLOOK_CONNECTION_ID": "conn-id", "ALERT_RECIPIENTS": "a@x.com;b@x.com"})
    acts = deployed_pipeline(fabric_api)["properties"]["activities"]
    if_true = next(a for a in acts if a["name"] == "If alerts")["typeProperties"]["ifTrueActivities"]
    alert = next(a for a in if_true if a["type"] == "Office365Email")
    assert alert["typeProperties"]["subject"] == "@variables('email_subject')"
    assert alert["typeProperties"]["body"] == "<p>@{variables('email_body')}</p>"
    assert alert["externalReferences"]["connection"] == "conn-id"
    assert alert["typeProperties"]["to"] == "a@x.com;b@x.com"
    fail = next(a for a in acts if a["type"] == "Fail")
    assert fail["dependsOn"] == [{"activity": "Email failure", "dependencyConditions": ["Completed"]}]


def test_rerun_updates_and_keeps_single_schedule(fabric_api):
    run_notebook("NB_Deploy_Tenant_Settings_Pipeline.ipynb", BASE)
    fabric_api.calls.clear()
    run_notebook("NB_Deploy_Tenant_Settings_Pipeline.ipynb", BASE)
    assert any(url.endswith("/updateDefinition") for _, url, _ in fabric_api.calls)
    assert len(fabric_api.schedules) == 1
