import asyncio
from contextlib import asynccontextmanager
from copy import deepcopy
from uuid import uuid4
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from pilot.api import create_app
from pilot.chapter import SPEC
from pilot.chapter_features import initialize
from pilot.core import compare, run
from pilot.corpus import LocalTools, PilotError, load_snapshot
from pilot.network_math import calculate_ipv4, subnet
from pilot.mcp_client import RemoteTools
from pilot.store import Store


class Calculator:
    def __init__(self):
        self.calls = []
        self.corrupt = False

    async def call(self, name, arguments):
        self.calls.append((name, arguments))
        assert name == "calculate_ipv4"
        reply = await calculate_ipv4(**arguments)
        if self.corrupt and reply["status"] == "completed":
            reply["result"]["usable_hosts"] += 1
        return reply


async def local_compare(request):
    return await compare(**request.model_dump())


@pytest.fixture
def lab(tmp_path):
    store = Store("sqlite:///" + str(tmp_path / "chapter.sqlite"))
    store.seed()
    initialize(store)
    tools = Calculator()
    with TestClient(create_app(store, local_compare, tools)) as client:
        yield client, tools, store
    store.engine.dispose()


def test_chapter_identity_seven_distinct_questions_and_api_contract(lab):
    client, _, _ = lab
    assert client.get("/chapter").json()["number"] == SPEC.number
    learning = client.get("/knowledge").json()
    assert len(learning["questions"]) == 7
    assert len({q["question"] for q in learning["questions"]}) == 7
    assert all("correct" not in q for q in learning["questions"])
    assert f"Chapter {SPEC.number}" in client.get("/openapi.json").json()["info"]["title"]
    assert "chapter_features.py" in {row["name"] for row in client.get("/code").json()}


def test_emitted_runtime_order_and_denial_has_no_dispatch():
    result = asyncio.run(run("observation-driven", LocalTools(load_snapshot()["documents"]),
                             max_reads=1))
    assert result.reason_code == "READ_BUDGET_EXHAUSTED"
    assert result.reads == 1
    assert result.events[-1]["phase"] == "denied"
    denied_step = result.events[-1]["step"]
    assert not any(e["phase"] == "dispatched" and e["step"] == denied_step for e in result.events)
    for step in {e["step"] for e in result.events if e["phase"] == "dispatched"}:
        phases = [e["phase"] for e in result.events if e["step"] == step]
        assert phases.index("proposed") < phases.index("admitted") < phases.index("dispatched")
        assert phases.index("dispatched") < phases.index("observed")


def test_runtime_failure_retains_completed_work():
    class FailingTools(LocalTools):
        async def read(self, identifier):
            raise PilotError("TOOL_UNAVAILABLE")
    result = asyncio.run(run("observation-driven", FailingTools(load_snapshot()["documents"])))
    assert result.reason_code == "TOOL_UNAVAILABLE"
    assert any(e["phase"] == "observed" and e["operation"] == "search" for e in result.events)
    assert result.events[-1]["phase"] == "failed"
    assert result.reads == 1


@pytest.mark.parametrize("is_error,text,expected", [
    (True, "{}", "TOOL_FAILED"),
    (False, None, "TOOL_OUTPUT_INVALID"),
    (False, "{", "TOOL_OUTPUT_INVALID"),
    (False, '{"matches":[]}', None),
])
def test_sdk_task_groups_do_not_reclassify_reply_validation(monkeypatch, is_error, text, expected):
    @asynccontextmanager
    async def transport(*args, **kwargs):
        try:
            yield None, None, None
        except Exception as exc:
            raise ExceptionGroup("SDK task group", [exc]) from exc

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def initialize(self):
            return None

        async def call_tool(self, *args):
            return SimpleNamespace(isError=is_error, content=[] if text is None else
                                   [SimpleNamespace(type="text", text=text)])

    monkeypatch.setattr("pilot.mcp_client.streamablehttp_client", transport)
    monkeypatch.setattr("pilot.mcp_client.ClientSession", lambda *args: Session())
    if expected is None:
        assert asyncio.run(RemoteTools().call("search_course", {})) == {"matches": []}
    else:
        with pytest.raises(PilotError) as caught:
            asyncio.run(RemoteTools().call("search_course", {}))
        assert caught.value.code == expected


@pytest.mark.parametrize("cidr,count", [
    ("0.0.0.0/0", 4294967294), ("192.0.2.17/26", 62),
    ("192.0.2.0/30", 2), ("192.0.2.0/31", 2), ("192.0.2.1/32", 1),
])
def test_ipv4_boundaries_without_enumerating_addresses(cidr, count):
    result = subnet(cidr)
    assert result["usable_hosts"] == count
    if result["prefix"] >= 31:
        assert result["broadcast"] is None


@pytest.mark.parametrize("cidr", [
    "", "192.0.2.1", "192.0.2.1/33", "2001:db8::1/64", "999.0.2.1/24",
    "192.0.2.1/-1", "192.0.2.1/032", "192.0.2.1/255.255.255.0",
])
def test_invalid_subnets_reject_before_dispatch(lab, cidr):
    with pytest.raises(ValueError):
        subnet(cidr)
    if SPEC.number == 3:
        client, tools, _ = lab
        assert client.post("/tools/subnet", json={"cidr": cidr}).status_code == 422
        assert not tools.calls


@pytest.mark.skipif(SPEC.number != 2, reason="Chapter 2 endpoint")
def test_runtime_endpoint_returns_actual_events(lab):
    client, _, _ = lab
    response = client.post("/runtime", json={"scenario": "changed-reference"})
    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert response.json()["events"][-1]["phase"] == "validated"


@pytest.mark.skipif(SPEC.number != 3, reason="Chapter 3 endpoint")
def test_real_tool_contract_and_corrupt_output_is_explicit(lab):
    client, tools, _ = lab
    result = client.post("/tools/subnet", json={"cidr": "192.0.2.17/26"})
    assert result.status_code == 200
    assert result.json()["result"]["usable_hosts"] == 62
    assert len(tools.calls) == 1
    tools.corrupt = True
    response = client.post("/tools/subnet", json={"cidr": "192.0.2.17/26"})
    assert response.status_code == 503 and response.json()["detail"] == "TOOL_OUTPUT_INVALID"


@pytest.mark.skipif(SPEC.number != 4, reason="Chapter 4 endpoint")
def test_durable_session_pause_resume_replay_and_conflicts(lab):
    client, _, store = lab
    session = client.post("/sessions", json={}).json()
    path = f"/sessions/{session['id']}/actions"
    payload = {"kind": "answer", "answer": 0, "expected_revision": 0,
               "idempotency_key": str(uuid4())}
    first = client.post(path, json=payload).json()
    replay = client.post(path, json=payload).json()
    assert first["revision"] == replay["revision"] == 1
    assert replay["replayed"] and replay["score"] == 1
    assert client.post(path, json={**payload, "answer": 1}).status_code == 409
    assert client.post(path, json={**payload, "idempotency_key": str(uuid4())}).status_code == 409
    paused = client.post(path, json={"kind": "pause", "expected_revision": 1,
                                    "idempotency_key": str(uuid4())}).json()
    assert paused["status"] == "paused"
    assert client.post(path, json={**payload, "expected_revision": 2,
                                  "idempotency_key": str(uuid4())}).status_code == 409
    assert client.post(path, json={"kind": "resume", "expected_revision": 2,
                                  "idempotency_key": str(uuid4())}).json()["revision"] == 3
    with TestClient(create_app(store, local_compare, Calculator())) as restarted:
        restored = restarted.get(f"/sessions/{session['id']}").json()
        assert restored["revision"] == 3 and restored["score"] == 1
        assert "correct" not in restored["question"]
        assert restarted.get(f"/sessions/{uuid4()}").status_code == 404


@pytest.mark.skipif(SPEC.number != 4, reason="Chapter 4 endpoint")
def test_complete_session_and_illegal_transition(lab):
    client, _, _ = lab
    session = client.post("/sessions", json={}).json()
    path = f"/sessions/{session['id']}/actions"
    for revision in range(3):
        response = client.post(path, json={
            "kind": "answer", "answer": revision, "expected_revision": revision,
            "idempotency_key": str(uuid4())})
        assert response.status_code == 200
    assert response.json()["status"] == "complete" and response.json()["score"] == 3
    assert response.json()["question"] is None
    assert client.post(path, json={"kind": "answer", "answer": 0, "expected_revision": 3,
                                  "idempotency_key": str(uuid4())}).status_code == 409


@pytest.mark.skipif(SPEC.number != 5, reason="Chapter 5 endpoint")
def test_architecture_decision_changes_with_measured_workload_and_allowances(lab):
    client, _, _ = lab
    stable = client.post("/architecture/compare", json={"workload": "stable"}).json()
    changing = client.post("/architecture/compare", json={"workload": "changing"}).json()
    assert stable["decision"] == "lookup"
    assert changing["decision"] == "observation-driven"
    assert len(changing["measurements"]) == 9
    adverse = client.post("/architecture/compare", json={"max_steps": 1}).json()
    assert adverse["status"] == "failed" and adverse["decision"] is None


@pytest.mark.skipif(SPEC.number != 6, reason="Chapter 6 endpoint")
def test_learning_passes_but_production_stays_blocked(lab):
    client, _, _ = lab
    response = client.post("/evaluation/run", json={})
    assert response.status_code == 200
    report = response.json()
    assert report["local_learning_gate"] == "passed"
    assert report["production_release_gate"] == "blocked"
    assert len(report["rows"]) == 15
    assert report["rows"][-1]["status"] == "blocked"
    assert {r["execution"] for r in report["rows"]} == {
        "agent-mcp", "mcp", "controlled-local", "unimplemented"}


@pytest.mark.skipif(SPEC.number != 6, reason="Chapter 6 endpoint")
def test_mutated_dependency_and_incorrect_tool_block_gates(lab):
    from pilot.chapter_features import evaluate
    _, tools, _ = lab
    tools.corrupt = True
    report = asyncio.run(evaluate(local_compare, tools))
    assert report["local_learning_gate"] == report["production_release_gate"] == "failed"
    async def broken(request):
        report = deepcopy(await local_compare(request))
        report["results"][-1]["status"] = "completed"
        report["results"][-1]["reason_code"] = "WRONG_OUTCOME"
        return report
    report = asyncio.run(evaluate(broken, Calculator()))
    assert report["local_learning_gate"] == "failed"
    assert any(row["status"] == "failed" for row in report["rows"])
