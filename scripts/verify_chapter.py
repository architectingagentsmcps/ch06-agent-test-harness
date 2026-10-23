"""Exercise the distinct chapter capability over the real deployed HTTP stack."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[1]
CHAPTER = json.loads((ROOT / "chapter.json").read_text())
BASE = f"http://127.0.0.1:{CHAPTER['port']}/api"


def request(path, body=None):
    payload = json.dumps(body).encode() if body is not None else None
    req = Request(BASE + path, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=100) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        return exc.code, json.load(exc)


def post(path, body):
    status, result = request(path, body)
    assert status == 200, (status, result)
    return result


def verify():
    checks, artifacts = [], {}
    number = CHAPTER["number"]
    if number == 2:
        result = post("/runtime", {"scenario": "changed-reference"})
        assert result["status"] == "completed" and result["events"][-1]["phase"] == "validated"
        denied = post("/runtime", {"max_reads": 1})
        assert denied["reason_code"] == "READ_BUDGET_EXHAUSTED"
        step = denied["events"][-1]["step"]
        assert not any(e["phase"] == "dispatched" and e["step"] == step for e in denied["events"])
        checks += ["actual agent runtime event ledger", "no tool dispatch after budget denial"]
        artifacts["ledger"] = result
    elif number == 3:
        for cidr, count in [("0.0.0.0/0", 4294967294), ("192.0.2.17/26", 62),
                            ("192.0.2.0/31", 2), ("192.0.2.1/32", 1)]:
            result = post("/tools/subnet", {"cidr": cidr})
            assert result["result"]["usable_hosts"] == count
            checks.append("actual MCP arithmetic " + cidr)
        for cidr in ["192.0.2.1/33", "2001:db8::1/64"]:
            assert request("/tools/subnet", {"cidr": cidr})[0] == 422
            checks.append("invalid API input rejected " + cidr)
    elif number == 4:
        session = post("/sessions", {})
        path = "/sessions/" + session["id"] + "/actions"
        commands = [{"kind": "answer", "answer": 0, "expected_revision": 0,
                     "idempotency_key": str(uuid4())} for _ in range(2)]
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda body: request(path, body), commands))
        assert sorted(status for status, _ in results) == [200, 409], results
        winner = commands[next(i for i, (status, _) in enumerate(results) if status == 200)]
        replay = post(path, winner)
        assert replay["replayed"] and replay["revision"] == 1 and replay["score"] == 1
        assert request(path, {**winner, "answer": 1})[0] == 409
        paused = post(path, {"kind": "pause", "expected_revision": 1,
                             "idempotency_key": str(uuid4())})
        assert paused["status"] == "paused"
        assert request(path, {**winner, "expected_revision": 2,
                              "idempotency_key": str(uuid4())})[0] == 409
        resumed = post(path, {"kind": "resume", "expected_revision": 2,
                              "idempotency_key": str(uuid4())})
        assert resumed["status"] == "active" and resumed["revision"] == 3
        checks += ["PostgreSQL concurrency: one accepted, one stale conflict",
                   "uncertain-ack retry did not grade twice", "changed payload key conflict",
                   "paused session rejects grading", "legal resume revision"]
        artifacts["retained_session"] = resumed
    elif number == 5:
        stable = post("/architecture/compare", {"workload": "stable"})
        changing = post("/architecture/compare", {"workload": "changing"})
        adverse = post("/architecture/compare", {"max_steps": 1})
        assert stable["decision"] == "lookup"
        assert changing["decision"] == "observation-driven"
        assert adverse["decision"] is None and adverse["status"] == "failed"
        checks += ["stable workload selects lookup", "changed path selects observed-reference policy",
                   "insufficient allowance yields explicit no eligible candidate"]
        artifacts = {"stable": stable, "changing": changing, "adverse": adverse}
    elif number == 6:
        result = post("/evaluation/run", {})
        assert result["local_learning_gate"] == "passed"
        assert result["production_release_gate"] == "blocked"
        assert len(result["rows"]) == 15 and all(r["status"] == "passed" for r in result["rows"][:-1])
        assert result["rows"][-1]["status"] == "blocked"
        checks += ["fourteen implemented evaluations passed", "production identity gate remains blocked"]
        artifacts["evaluation"] = result
    else:
        raise ValueError("Unsupported chapter verification")
    return {"status": "passed", "chapter": number, "checks": checks, "artifacts": artifacts,
            "scope": "Real deterministic author-machine Compose rehearsal, not production qualification"}


if __name__ == "__main__":
    result = verify()
    destination = ROOT / "docs/evidence/chapter-runtime.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"status": result["status"], "chapter": result["chapter"],
                      "checks": len(result["checks"])}))
