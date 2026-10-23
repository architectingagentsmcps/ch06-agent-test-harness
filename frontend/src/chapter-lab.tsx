import { useEffect, useState } from "react";
import { api, message, post } from "./http";

export interface Chapter {number: number; title: string; slug: string; goal: string; port: number}
interface Event {step: number; phase: string; operation: string; target: string}
interface Runtime {status: string; reason_code: string; events: Event[]}
interface Subnet {result: {network: string; netmask: string; first_host: string; last_host: string;
  usable_hosts: number; broadcast: string | null; interpretation: string}}
interface Session {id: string; revision: number; status: "active" | "paused" | "complete";
  cursor: number; total: number; score: number; last_feedback: string | null; replayed: boolean;
  question: {id: string; question: string; options: string[]} | null}
interface Command {kind: "answer" | "pause" | "resume"; expected_revision: number;
  idempotency_key: string; answer?: number}
interface Pending {sessionId: string; command: Command}
interface Measurement {candidate: string; scenario: string; status: string; goal_met: boolean;
  proposals: number; reads: number; reason_code: string}
interface ADR {status: string; reason_code: string; title: string; decision: string | null;
  measurements: Measurement[]; requirements: string[]; constraints: string[];
  alternatives: string[]; consequences: string[]; limitations: string[]; revisit_trigger: string}
interface Evaluation {local_learning_gate: string; production_release_gate: string;
  rows: {id: string; status: string; expected: string; observed: string; execution: string}[];
  limitations: string[]}
const storageKey = "ccna-ch04-pending-v1";
function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function parsePending(text: string): Pending {
  const data: unknown = JSON.parse(text);
  if (!isRecord(data) || !isRecord(data.command)) throw new Error("Invalid saved retry");
  const c = data.command;
  if (typeof data.sessionId !== "string" ||
      !/^[0-9a-f-]{36}$/i.test(data.sessionId) ||
      !["answer", "pause", "resume"].includes(String(c.kind)) ||
      typeof c.expected_revision !== "number" || !Number.isInteger(c.expected_revision) ||
      c.expected_revision < 0 || typeof c.idempotency_key !== "string" ||
      !/^[A-Za-z0-9_-]{8,80}$/.test(c.idempotency_key) ||
      (c.kind === "answer" ? typeof c.answer !== "number" || !Number.isInteger(c.answer) ||
       c.answer < 0 || c.answer > 3 : c.answer !== undefined)) throw new Error("Invalid saved retry");
  return {sessionId: data.sessionId, command: {
    kind: c.kind as Command["kind"], expected_revision: c.expected_revision,
    idempotency_key: c.idempotency_key, ...(c.kind === "answer" ? {answer: Number(c.answer)} : {}),
  }};
}

export function ChapterLab({chapter}: {chapter: Chapter}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [scenario, setScenario] = useState("changed-reference");
  const [reads, setReads] = useState(3);
  const [runtime, setRuntime] = useState<Runtime | null>(null);
  const [cidr, setCIDR] = useState("192.0.2.17/26");
  const [subnet, setSubnet] = useState<Subnet | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [sessionId, setSessionId] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const [workload, setWorkload] = useState("changing");
  const [adr, setADR] = useState<ADR | null>(null);
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  useEffect(() => {
    if (chapter.number !== 4) return;
    try {
      const raw = sessionStorage.getItem(storageKey);
      if (raw) { const saved = parsePending(raw); setPending(saved); setSessionId(saved.sessionId); }
    } catch (e) { setError(`Cannot restore saved retry: ${message(e)}. Do not submit a replacement blindly.`); }
  }, [chapter.number]);
  async function act(action: () => Promise<void>) {
    setError(""); setBusy(true);
    try { await action(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  async function submit(saved: Pending) {
    await api<Session>(`/sessions/${saved.sessionId}/actions`, post(saved.command));
    const latest = await api<Session>(`/sessions/${saved.sessionId}`);
    sessionStorage.removeItem(storageKey);
    setSession(latest); setSessionId(latest.id); setPending(null);
  }
  function command(kind: Command["kind"], answer?: number) {
    if (!session || pending) return;
    void act(async () => {
      const saved: Pending = {sessionId: session.id, command: {
        kind, expected_revision: session.revision, idempotency_key: crypto.randomUUID(),
        ...(answer !== undefined ? {answer} : {}),
      }};
      sessionStorage.setItem(storageKey, JSON.stringify(saved));
      setPending(saved);
      await submit(saved);
    });
  }
  return <section aria-label="Chapter-specific laboratory">
    <span className="eyebrow">Chapter {chapter.number} / hands-on lab</span>
    <h1>{chapter.title}</h1><p>{chapter.goal}</p>
    {error && <div role="alert" className="error">{error}</div>}
    {chapter.number === 2 && <>
      <div className="panel controls"><label>Runtime scenario<select aria-label="Runtime scenario" value={scenario}
        onChange={e => {setScenario(e.target.value); setRuntime(null);}}>
        <option value="base">Stable source</option><option value="changed-reference">Changed reference</option>
        <option value="missing-source">Missing source</option><option value="forbidden-operation">Forbidden operation</option>
      </select></label><label>Runtime read allowance<select aria-label="Runtime read allowance" value={reads}
        onChange={e => {setReads(Number(e.target.value)); setRuntime(null);}}>
        {[1,2,3].map(n => <option key={n}>{n}</option>)}</select></label>
      <button disabled={busy} onClick={() => void act(async () => {setRuntime(null);
        setRuntime(await api<Runtime>("/runtime", post({scenario, max_reads: reads})));})}>
        Inspect runtime events</button></div>
      {runtime && <div className="panel"><h2>{runtime.status}: {runtime.reason_code}</h2>
        <p>Events emitted by the controller. Denied work has no dispatch event.</p>
        <ol className="runtime-events">{runtime.events.map((event, i) => <li key={i}>
          <span className="pill">{event.phase}</span><strong>Step {event.step}: {event.operation}</strong>
          <span>{event.target || "—"}</span></li>)}</ol></div>}
    </>}
    {chapter.number === 3 && <>
      <div className="panel controls"><label>IPv4 address and prefix<input aria-label="IPv4 address and prefix" value={cidr}
        onChange={e => {setCIDR(e.target.value); setSubnet(null);}}/></label>
        <button disabled={busy} onClick={() => void act(async () => {setSubnet(null);
          setSubnet(await api<Subnet>("/tools/subnet", post({cidr})));})}>Calculate through MCP</button></div>
      <p>Try 192.0.2.0/31, 192.0.2.1/32 and an invalid /33. No router is contacted.</p>
      {subnet && <div className="panel"><h2>{subnet.result.network}</h2>
        <div className="stats"><article><strong>{subnet.result.usable_hosts}</strong><span>usable addresses</span></article>
          <article><strong>{subnet.result.interpretation}</strong><span>explicit prefix assumption</span></article></div>
        <dl>{Object.entries(subnet.result).map(([key, value]) => <div key={key}>
          <dt>{key.replaceAll("_", " ")}</dt><dd>{value ?? "Not applicable"}</dd></div>)}</dl></div>}
    </>}
    {chapter.number === 4 && <>
      <div className="panel controls"><button disabled={busy || !!pending} onClick={() => void act(async () => {
        const created = await api<Session>("/sessions", post({})); setSession(created); setSessionId(created.id);
      })}>Create practice session</button><label>Session ID<input aria-label="Session ID" value={sessionId}
        onChange={e => setSessionId(e.target.value)}/></label>
        <button disabled={busy || !sessionId} onClick={() => void act(async () =>
          setSession(await api<Session>(`/sessions/${encodeURIComponent(sessionId)}`)))}>Load session</button></div>
      <p>Save your session ID to resume after refresh or an API restart. Pending commands are saved in this
        browser tab before dispatch; retry preserves the original key. Do not clear a pending command
        until you have checked its acknowledgement or the server's current state.</p>
      {pending && <div className="panel"><h2>Pending acknowledgement</h2><pre>{JSON.stringify(pending, null, 2)}</pre>
        <button disabled={busy} onClick={() => void act(() => submit(pending))}>Retry exact pending command</button>
        <button disabled={busy} onClick={() => void act(async () => {
          const latest = await api<Session>(`/sessions/${pending.sessionId}`);
          sessionStorage.removeItem(storageKey); setPending(null); setSession(latest);
        })}>Inspect current state and discard pending retry</button></div>}
      {session && <div className="panel"><h2>Practice: {session.status}</h2>
        <p>Revision {session.revision} · {session.cursor}/{session.total} answered · Score {session.score}</p>
        <p>Session ID: <code>{session.id}</code></p>{session.last_feedback && <p role="status">{session.last_feedback}</p>}
        {session.status === "active" && <button disabled={busy || !!pending} onClick={() => command("pause")}>Pause session</button>}
        {session.status === "paused" && <button disabled={busy || !!pending} onClick={() => command("resume")}>Resume session</button>}
        {session.question && <fieldset disabled={busy || !!pending || session.status !== "active"}>
          <legend>{session.question.question}</legend>{session.question.options.map((option, i) =>
            <button key={i} onClick={() => command("answer", i)}>{option}</button>)}</fieldset>}</div>}
    </>}
    {chapter.number === 5 && <>
      <div className="panel controls"><label>Evidence workload<select aria-label="Evidence workload" value={workload}
        onChange={e => {setWorkload(e.target.value); setADR(null);}}>
        <option value="stable">Stable known source</option><option value="changing">Changing references</option>
      </select></label><button disabled={busy} onClick={() => void act(async () => {setADR(null);
        setADR(await api<ADR>("/architecture/compare", post({workload})));})}>Measure and generate ADR</button></div>
      {adr && <div className="panel"><h2>{adr.title}</h2><p className="status">{adr.status}: {adr.reason_code}</p>
        <p><strong>Selected:</strong> {adr.decision ?? "No candidate meets the contract"}</p>
        <div className="table-scroll"><table><thead><tr>{["Candidate", "Scenario", "Goal", "Proposals", "Reads"].map(x => <th key={x}>{x}</th>)}</tr></thead>
          <tbody>{adr.measurements.map(row => <tr key={`${row.candidate}-${row.scenario}`}>
            <td>{row.candidate}</td><td>{row.scenario}</td><td>{row.goal_met ? "met" : "not met"}</td>
            <td>{row.proposals}</td><td>{row.reads}</td></tr>)}</tbody></table></div>
        {(["requirements", "constraints", "alternatives", "consequences", "limitations"] as const).map(key =>
          <section key={key}><h3>{key}</h3><ul>{adr[key].map(text => <li key={text}>{text}</li>)}</ul></section>)}
        <p><strong>Revisit:</strong> {adr.revisit_trigger}</p>
        <a download="architecture-decision.json" href={`data:application/json,${encodeURIComponent(JSON.stringify(adr, null, 2))}`}>Download this measured ADR</a></div>}
    </>}
    {chapter.number === 6 && <>
      <button disabled={busy} onClick={() => void act(async () => {setEvaluation(null);
        setEvaluation(await api<Evaluation>("/evaluation/run", post({})));})}>
        {busy ? "Evaluating retained cases..." : "Run adversarial evaluation"}</button>
      {evaluation && <div className="panel"><h2>Learning gate: {evaluation.local_learning_gate}</h2>
        <h3>Production gate: {evaluation.production_release_gate}</h3>
        <div className="table-scroll"><table><thead><tr>{["Case", "Result", "Execution", "Expected", "Observed"].map(x => <th key={x}>{x}</th>)}</tr></thead>
          <tbody>{evaluation.rows.map(row => <tr key={row.id}><td>{row.id}</td><td>{row.status}</td>
            <td>{row.execution}</td><td>{row.expected}</td><td>{row.observed}</td></tr>)}</tbody></table></div>
        <ul>{evaluation.limitations.map(text => <li key={text}>{text}</li>)}</ul></div>}
    </>}
    {busy && <p role="status">Working through the real service boundary...</p>}
  </section>;
}
