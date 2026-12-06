"""Run the Fabric notebooks locally with notebookutils, the Fabric API and OneLake mocked out.

Cells run in order in one namespace; parameter overrides are applied right after the
parameter cell, which is what Fabric does when a pipeline passes parameters.
"""
import json
import sys
import types
from pathlib import Path

import pytest

NOTEBOOKS = Path(__file__).resolve().parent.parent / "notebooks"


class NotebookExit(Exception):
    def __init__(self, value):
        super().__init__(value)
        self.value = value


class FakeResponse:
    def __init__(self, status_code=200, body=None, headers=None):
        self.status_code = status_code
        self._body = body if body is not None else {}
        self.headers = headers or {}
        self.text = json.dumps(self._body)
        self.content = self.text.encode()

    def json(self):
        return self._body


def _install_notebookutils(monkeypatch):
    def _exit(value):
        raise NotebookExit(value)

    fake = types.SimpleNamespace(
        credentials=types.SimpleNamespace(getSecret=lambda vault, name: f"secret-{name}",
                                          getToken=lambda audience: "fake-token"),
        notebook=types.SimpleNamespace(exit=_exit),
    )
    monkeypatch.setitem(sys.modules, "notebookutils", fake)


def run_notebook(name, overrides):
    """Execute a notebook; return the parsed exit value (or the namespace if it never exits)."""
    nb = json.loads((NOTEBOOKS / name).read_text())
    ns = {}
    for cell in nb["cells"]:
        if cell["cell_type"] != "code":
            continue
        try:
            exec(cell["source"], ns)
        except NotebookExit as e:
            return json.loads(e.value)
        if "parameters" in cell["metadata"].get("tags", []):
            ns.update(overrides)
    return ns


@pytest.fixture
def fabric(monkeypatch):
    """Mocks for the monitor notebook. Set fabric.pages to the API pages to return."""
    import requests
    import time

    _install_notebookutils(monkeypatch)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    state = types.SimpleNamespace(pages=[], get_calls=[], responses=None)

    def fake_post(url, data=None, timeout=None, **kw):
        return FakeResponse(200, {"access_token": "spn-token"})

    def fake_get(url, headers=None, params=None, timeout=None, **kw):
        state.get_calls.append(params)
        if state.responses:
            return state.responses.pop(0)
        index = 0 if not params else int(params["continuationToken"])
        return FakeResponse(200, state.pages[index])

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr(requests, "get", fake_get)
    return state


@pytest.fixture
def run_monitor(fabric, tmp_path):
    def _run(settings, **overrides):
        fabric.pages = [{"value": settings}]
        params = {"TABLES_ROOT": str(tmp_path / "Tables"), **overrides}
        return run_notebook("NB_Tenant_Settings_Monitor.ipynb", params)
    _run.tables = tmp_path / "Tables"
    return _run


@pytest.fixture
def fabric_api(monkeypatch):
    """Mocks for the deploy notebook's REST calls."""
    import requests
    import time

    _install_notebookutils(monkeypatch)
    monkeypatch.setattr(time, "sleep", lambda s: None)
    state = types.SimpleNamespace(pipelines=[], schedules=[], calls=[])

    def fake_request(method, url, headers=None, json=None, timeout=None):
        state.calls.append((method, url, json))
        if method == "GET" and "type=Notebook" in url:
            return FakeResponse(200, {"value": [{"id": "nb-id", "displayName": "NB_Tenant_Settings_Monitor"}]})
        if method == "GET" and "type=DataPipeline" in url:
            return FakeResponse(200, {"value": state.pipelines})
        if method == "GET" and url.endswith("/schedules"):
            return FakeResponse(200, {"value": state.schedules})
        if method == "POST" and url.endswith("/items"):
            state.pipelines.append({"id": "pl-id", "displayName": json["displayName"]})
            return FakeResponse(201, {"id": "pl-id"})
        if method == "POST" and url.endswith("/schedules"):
            state.schedules.append({"id": "sch-id", "enabled": True, "configuration": json["configuration"]})
            return FakeResponse(201, state.schedules[-1])
        if method == "POST" and url.endswith("/updateDefinition"):
            return FakeResponse(200, {})
        raise AssertionError(f"unexpected call {method} {url}")

    monkeypatch.setattr(requests, "request", fake_request)
    return state
