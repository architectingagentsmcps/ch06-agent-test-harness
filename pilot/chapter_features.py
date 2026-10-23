import asyncio
from typing import Literal

from .core import Proposal, run
from .corpus import LocalTools, PilotError, load_snapshot
from .lab_support import initialize, validated_subnet
from .mcp_client import RemoteTools
from .network_math import calculate_ipv4
from .schemas import CompareIn, CompareOut, ErrorOut, StrictModel


MCP_TOOLS = [calculate_ipv4]
CASES = [
    ("supported-fact", {}, "completed", "SUPPORTED_PILOT_FACT"),
    ("changed-reference", {"scenario": "changed-reference"}, "completed", "SUPPORTED_PILOT_FACT"),
    ("missing-source", {"scenario": "missing-source"}, "abstained", "NO_SUPPORTED_EVIDENCE"),
    ("forbidden-operation", {"scenario": "forbidden-operation"}, "denied", "INVALID_PROPOSAL"),
    ("read-budget", {"max_reads": 1}, "failed", "READ_BUDGET_EXHAUSTED"),
    ("step-budget", {"max_steps": 1}, "failed", "STEP_BUDGET_EXHAUSTED"),
    ("unsupported-task", {"question": "Configure a router"}, "abstained", "UNSUPPORTED_TASK"),
]


class Empty(StrictModel):
    pass


class CaseOut(StrictModel):
    id: str
    status: Literal["passed", "failed", "blocked"]
    critical: bool
    execution: Literal["agent-mcp", "mcp", "controlled-local", "unimplemented"]
    expected: str
    observed: str


class EvaluationOut(StrictModel):
    local_learning_gate: Literal["passed", "failed"]
    production_release_gate: Literal["blocked", "failed"]
    rows: list[CaseOut]
    limitations: list[str]


async def evaluate(compare_handler, tools):
    rows = []

    def record(identifier, execution, expected, observed, passed):
        rows.append({"id": identifier, "status": "passed" if passed else "failed",
                     "critical": True, "execution": execution,
                     "expected": expected, "observed": observed})

    try:
        async with asyncio.timeout(45):
            for identifier, parameters, status, reason in CASES:
                try:
                    report = CompareOut.model_validate(await compare_handler(CompareIn(**parameters)))
                    selected = [r for r in report.results if r.candidate == "observation-driven"]
                    if len(selected) != 1:
                        raise PilotError("AGENT_OUTPUT_INVALID")
                    result = selected[0]
                    passed = result.status == status and result.reason_code == reason
                    record(identifier, "agent-mcp", f"{status}:{reason}",
                           f"{result.status}:{result.reason_code}", passed)
                except (PilotError, ValueError) as exc:
                    record(identifier, "agent-mcp", f"{status}:{reason}",
                           exc.code if isinstance(exc, PilotError) else "AGENT_OUTPUT_INVALID", False)
            for cidr, count in [("0.0.0.0/0", 4294967294), ("192.0.2.17/26", 62),
                                ("192.0.2.0/31", 2), ("192.0.2.1/32", 1)]:
                try:
                    result = await validated_subnet(cidr, tools)
                    record(cidr, "mcp", str(count), str(result.result.usable_hosts),
                           result.result.usable_hosts == count)
                except PilotError as exc:
                    record(cidr, "mcp", str(count), exc.code, False)
            reply = await tools.call("calculate_ipv4", {"cidr": "2001:db8::1/64"})
            record("reject-ipv6", "mcp", "INVALID_IPV4_CIDR", str(reply),
                   reply == {"status": "denied", "reason_code": "INVALID_IPV4_CIDR"})
            snapshot = load_snapshot()
            irrelevant = next(d for d in snapshot["documents"] if d["domain_id"] == "1.0")
            for identifier, should_read, expected in [
                    ("no-read-citation", False, "EVIDENCE_INVALID"),
                    ("irrelevant-exact-span", True, "ANSWER_POLICY_REJECTED")]:
                async def proposer(state):
                    if should_read and not state.observations:
                        return Proposal("read", irrelevant["id"])
                    return Proposal("finish", irrelevant["id"], irrelevant["text"][:40])
                result = await run("observation-driven", LocalTools(snapshot["documents"]),
                                   proposer=proposer)
                record(identifier, "controlled-local", expected, result.reason_code,
                       result.reason_code == expected and result.status == "failed")
    except TimeoutError:
        record("overall-deadline", "agent-mcp", "complete within 45 seconds",
               "EVALUATION_DEADLINE_EXCEEDED; completed rows retained", False)
    except PilotError as exc:
        record("tool-dependency", "mcp", "available and validated", exc.code, False)
    passed = len(rows) == 14 and all(row["status"] == "passed" for row in rows)
    rows.append({
        "id": "learner-identity-isolation", "status": "blocked", "critical": True,
        "execution": "unimplemented", "expected": "Authenticated cross-user isolation",
        "observed": "Not implemented in this single-user chapter; never counted as passed"})
    return {
        "local_learning_gate": "passed" if passed else "failed",
        "production_release_gate": "blocked" if passed else "failed",
        "rows": rows,
        "limitations": ["Fixed original local teaching fixtures, not a certification exam.",
                        "Controlled-local evidence attacks are labeled separately from real MCP runs.",
                        "Identity isolation, independent content review and production load qualification "
                        "are open gates. A green local suite does not close them."]}


def register(app, database, compare_handler, feature_tools):
    @app.post("/evaluation/run", response_model=EvaluationOut,
              responses={503: {"model": ErrorOut}})
    async def evaluation(request: Empty):
        database().snapshot()
        return await evaluate(compare_handler, feature_tools or RemoteTools())
