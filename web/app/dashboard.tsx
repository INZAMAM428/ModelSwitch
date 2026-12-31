"use client";
import { useState, useEffect } from "react";
import {
  ArrowRight,
  ArrowLeftRight,
  ArrowUpRight,
  Activity,
  Check,
  Download,
  FileDiff,
  FlaskConical,
  Play,
  Scale,
  ShieldCheck,
  SlidersHorizontal,
  Square,
  TriangleAlert,
  Table2,
  ChevronRight,
} from "lucide-react";

type Task = {
  id: string;
  prompt: string;
  expected: string;
  critical: boolean;
  group: string;
};
type Card = {
  repo: string;
  license: string | null;
  revision: string;
  bases: string[];
};
type Profile = { id: string; model: string; provider: string; cards: Card[] };
type Raw = {
  id: string;
  started: string;
  platform: string;
  manifest: { active: string; profiles: Profile[] };
  tasks: Task[];
  runs: {
    id: string;
    rows: { answer: string; ms: number; correct: boolean }[];
  }[];
};
type Metric = {
  id: string;
  accuracy: number;
  passed: string[];
  p95_ms: number;
  p50_ms: number;
  memory_mib: number | null;
  monthly_usd: number | null;
  critical_misses: string[];
  gains: string[];
  regressions: string[];
  license_issues: string[];
  reasons: string[];
};
type RecordRun = {
  title?: string;
  patch?: string;
  decision: {
    policy: {
      objective: string;
      max_regressions: number;
      max_loss_pp: number;
      block_critical: boolean;
      allowed_licenses: string[];
      monthly_requests: number;
    };
    status: string;
    winner: string | null;
    metrics: Metric[];
  };
  report: Raw;
};
type Job = {
  id: string;
  status: string;
  started: string;
  done: number;
  total: number;
  info: string;
};
const fmt = (n: number, d = 1) =>
  Number(n.toFixed(d)).toLocaleString("en-US", { maximumFractionDigits: d });
const names: Record<string, string> = {
  "qwen-0-5b": "Qwen 2.5 · 0.5B",
  "qwen-1-5b": "Qwen 2.5 · 1.5B",
  "smol-360m": "SmolLM2 · 360M",
};
const name = (id: string) => names[id] || id;
const objectives: Record<string, string> = {
  accuracy: "Best accuracy",
  p95_ms: "Lowest p95 latency",
  memory_mib: "Least memory",
  monthly_usd: "Lowest cost",
};
const tabs = ["Overview", "Task explorer", "License review", "Migration"];
const icons = [Activity, Table2, Scale, FileDiff];
function download(file: string, content: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([content], { type: "application/octet-stream" }),
  );
  link.download = file;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1200);
}
async function api(path: string, post = false) {
  const r = await fetch("/api/runs" + path, {
    cache: "no-store",
    method: post ? "POST" : "GET",
    headers: { "X-ModelSwitch": "1" },
  });
  const value = await r.json();
  if (!r.ok) throw Error(value.detail || "Request failed");
  return value;
}
export default function Dashboard({
  records,
}: {
  records?: Record<string, RecordRun>;
}) {
  const [jobs, setJobs] = useState<Job[]>([]),
    [id, setId] = useState(records ? "upgrade" : ""),
    [run, setRun] = useState<RecordRun>(),
    [error, setError] = useState(""),
    [pending, setPending] = useState(false);
  const active = jobs.find((j) => ["queued", "running"].includes(j.status));
  const current = jobs.find((j) => j.id === id);
  useEffect(() => {
    if (records) return;
    let live = true,
      timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const list: Job[] = await api("");
        if (!live) return;
        setJobs(list);
        setId((prev) => prev || list[0]?.id || "");
      } catch (e) {
        if (live) setError(String(e));
      }
      if (live) timer = setTimeout(poll, 1400);
    }
    poll();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [records]);
  useEffect(() => {
    setRun(undefined);
    if (records) {
      setRun(records[id]);
      return;
    }
    if (!id || current?.status !== "completed") return;
    let live = true;
    api("/" + id)
      .then(async (data: RecordRun) => {
        if (data.decision.status === "switch") {
          try {
            data.patch = (await api("/" + id + "/patch")).patch;
          } catch {
            data.patch = "";
          }
        }
        if (live) {
          setRun(data);
          setError("");
        }
      })
      .catch((e) => live && setError(String(e)));
    return () => {
      live = false;
    };
  }, [id, records, current?.status]);
  async function start() {
    setPending(true);
    setError("");
    try {
      if (active) await api("/" + active.id + "/stop", true);
      else {
        const data = await api("", true);
        setId(data.id);
      }
      setJobs(await api(""));
    } catch (e) {
      setError(String(e));
    } finally {
      setPending(false);
    }
  }
  return (
    <>
      <header>
        <nav>
          <span className="logo">
            <ArrowLeftRight size={23} />
          </span>
          <strong>ModelSwitch</strong>
          <span className="divider" />{" "}
          <span className="subtle">Evaluation workspace</span>
          <span className="spacer" />
          <span className="mode">
            <i />
            {records ? "Offline replay" : "Local server"}
          </span>
          {!records && (
            <button className="primary" disabled={pending} onClick={start}>
              {active ? (
                <>
                  <Square size={14} />
                  Stop run
                </>
              ) : (
                <>
                  <Play size={14} />
                  Run benchmark
                </>
              )}
            </button>
          )}
        </nav>
      </header>
      <main>
        <div className="row heading">
          <div>
            <div className="eyebrow">MODEL EVALUATION</div>
            <h1>Migration review</h1>
          </div>
          <div className="controls">
            <select
              aria-label="Evaluation"
              value={id}
              onChange={(e) => setId(e.target.value)}
            >
              {records
                ? Object.entries(records).map(([k, v]) => (
                    <option value={k} key={k}>
                      {v.title}
                    </option>
                  ))
                : jobs.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.started} · {j.status}
                    </option>
                  ))}
            </select>
            <button
              disabled={!run}
              onClick={() =>
                run &&
                download("results.json", JSON.stringify(run.report, null, 2))
              }
            >
              <Download size={16} />
              Export JSON
            </button>
          </div>
        </div>
        {error && <p role="alert">{error}</p>}
        {active && (
          <div className="panel line">
            <div className="row">
              <b>
                {active.status} · {active.info}
              </b>
              {active.done} / {active.total} tasks
            </div>
            <progress value={active.done} max={active.total || 1} />
          </div>
        )}
        {run ? (
          <Review key={id} data={run} />
        ) : (
          !active && (
            <div className="panel">
              {current?.status === "failed"
                ? "Run failed (" +
                  current.info +
                  "). Check the model server, weights and credentials. No partial score was saved."
                : current?.status === "cancelled"
                  ? "Run stopped. No partial score was saved."
                  : id
                    ? "Loading evaluation…"
                    : "Start a run to compare the models in your configured application."}
            </div>
          )
        )}
        <footer>
          ModelSwitch v1.0.0 <span>INZAMAM428</span>
        </footer>
      </main>
    </>
  );
}
function Review({ data }: { data: RecordRun }) {
  const { report: r, decision: d } = data;
  const rows = d.metrics,
    active = r.manifest.active,
    base = rows.find((s) => s.id === active)!,
    n = r.tasks.length;
  const [tab, setTab] = useState(0),
    [focus, setFocus] = useState(
      d.winner && d.winner !== active
        ? d.winner
        : rows.find((s) => s.id !== active)!.id,
    ),
    [filter, setFilter] = useState("all"),
    [text, setText] = useState("");
  const [loss, setLoss] = useState(d.policy.max_loss_pp),
    [limit, setLimit] = useState(d.policy.max_regressions),
    [critical, setCritical] = useState(d.policy.block_critical);
  const simulated =
    loss !== d.policy.max_loss_pp ||
    limit !== d.policy.max_regressions ||
    critical !== d.policy.block_critical;
  function reasons(m: Metric) {
    const a = m.reasons.filter(
      (x) =>
        ![
          "Critical task failed",
          "Too many regressions",
          "Accuracy loss exceeds limit",
        ].includes(x),
    );
    if (base.accuracy - m.accuracy > loss + 1e-9)
      a.push("Accuracy loss exceeds limit");
    if (m.regressions.length > limit) a.push("Too many regressions");
    if (critical && m.critical_misses.length) a.push("Critical task failed");
    return a;
  }
  const candidate = rows.find((s) => s.id === focus)!;
  const preferred = rows.find((s) => s.id === d.winner);
  const selected = r.runs.find((s) => s.id === focus)!.rows,
    orig = r.runs.find((s) => s.id === active)!.rows;
  const tasks = r.tasks
    .map((task, i) => ({ task, a: orig[i], b: selected[i] }))
    .filter(
      ({ task, a, b }) =>
        (filter === "all" ||
          (filter === "critical" && task.critical) ||
          (filter === "lost" && a.correct && !b.correct) ||
          (filter === "won" && !a.correct && b.correct) ||
          (filter === "wrong" && !b.correct)) &&
        (task.id + " " + task.prompt + " " + task.expected)
          .toLowerCase()
          .includes(text.toLowerCase()),
    );
  function explore(f: string) {
    setTab(1);
    setText("");
    setFilter(f);
  }
  const alternatives = (
    <select
      value={focus}
      onChange={(e) => setFocus(e.target.value)}
      aria-label="Compare candidate"
    >
      {rows
        .filter((x) => x.id !== active)
        .map((x) => (
          <option key={x.id} value={x.id}>
            {name(x.id)}
          </option>
        ))}
    </select>
  );
  const title =
    d.status === "switch"
      ? "Switch to " + name(d.winner!)
      : d.status === "keep"
        ? "Keep " + name(active)
        : "Manual review required";
  return (
    <>
      <div className="meta">
        {n} tasks <em /> {rows.length} models <em /> {r.platform} <em />{" "}
        {r.started.replace("T", " ").slice(0, 16)} UTC
      </div>
      <div className="tabs">
        {tabs.map((t, i) => {
          const Icon = icons[i];
          return (
            <button key={t} aria-pressed={tab === i} onClick={() => setTab(i)}>
              <Icon size={16} />
              {t}
            </button>
          );
        })}
      </div>
      {tab === 0 && (
        <>
          <div className={"hero " + (preferred ? "" : "warn")}>
            <div className="heroIcon">
              {preferred ? <ShieldCheck /> : <TriangleAlert />}
            </div>
            <div>
              <div className="eyebrow">
                POLICY DECISION · {objectives[d.policy.objective]}
              </div>
              <h2>{title}</h2>
              <p>
                {preferred && preferred !== base
                  ? name(active) +
                    " → " +
                    fmt(preferred.accuracy - base.accuracy) +
                    " pp accuracy change · " +
                    preferred.gains.length +
                    " recovered · " +
                    preferred.regressions.length +
                    " regressed"
                  : preferred
                    ? "The active profile ranks first under the saved policy."
                    : "No profile passes every required check."}
              </p>
            </div>
            <button onClick={() => setTab(3)}>
              Review migration <ArrowRight size={16} />
            </button>
          </div>
          <div className="panel board">
            <div className="row">
              <h3>Model comparison</h3>
              <span className="hint">Select a candidate to compare</span>
            </div>
            <div className="scroll">
              <table>
                <thead>
                  <tr>
                    {[
                      "Profile",
                      "Accuracy",
                      "Median",
                      "P95 latency",
                      "Peak RSS",
                      "Monthly cost",
                      "Policy",
                    ].map((h) => (
                      <th key={h}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {[base, ...rows.filter((x) => x !== base)].map((m) => (
                    <tr
                      key={m.id}
                      className={m === candidate ? "chosen" : ""}
                      onClick={() => m !== base && setFocus(m.id)}
                    >
                      <td>
                        {m === base ? (
                          <b>{name(m.id)}</b>
                        ) : (
                          <button className="plain">
                            {name(m.id)}
                            <ChevronRight size={14} />
                          </button>
                        )}
                        <small>
                          {m === base
                            ? "Active model"
                            : m === preferred
                              ? "Recommended"
                              : "Candidate"}
                        </small>
                      </td>
                      <td>
                        <div className="score">
                          <div className="track">
                            <i style={{ width: m.accuracy + "%" }} />
                          </div>
                          <b>{fmt(m.accuracy)}%</b>
                        </div>
                        <small>
                          {m.passed.length} / {n} correct
                        </small>
                      </td>
                      <td>{fmt(m.p50_ms)} ms</td>
                      <td>{fmt(m.p95_ms)} ms</td>
                      <td>
                        {m.memory_mib == null
                          ? "—"
                          : fmt(m.memory_mib, 0) + " MiB"}
                      </td>
                      <td>
                        {m.monthly_usd == null
                          ? "Unpriced"
                          : "$" + fmt(m.monthly_usd, 2)}
                      </td>
                      <td>
                        <span
                          title={m.reasons.join(" · ")}
                          className={"pill " + (m.reasons.length ? "bad" : "")}
                        >
                          {m.reasons.length ? (
                            <>
                              <TriangleAlert size={13} />
                              {m.reasons.length} blocked
                            </>
                          ) : (
                            <>
                              <Check size={14} />
                              Pass
                            </>
                          )}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="foot">
              Monthly estimates use {fmt(d.policy.monthly_requests, 0)} requests
              and configured token rates. Unpriced models have no cost estimate.
            </p>
          </div>
          <div className="split">
            <section className="panel">
              <div className="row">
                <h3>Task changes</h3>
                {alternatives}
              </div>
              <p>Compared with {name(active)}</p>
              <div className="stats">
                {[
                  ["Recovered", "won", candidate.gains.length],
                  ["Regressed", "lost", candidate.regressions.length],
                  [
                    "Critical misses",
                    "critical",
                    candidate.critical_misses.length,
                  ],
                ].map(([label, k, v]) => (
                  <button key={k} onClick={() => explore(String(k))}>
                    <b>{v}</b>
                    {label}
                    <ArrowUpRight size={15} />
                  </button>
                ))}
              </div>
              <div className="strip">
                {selected.map((a, i) => (
                  <button
                    key={i}
                    title={r.tasks[i].id + " · " + r.tasks[i].prompt}
                    aria-label={r.tasks[i].id}
                    className={
                      a.correct
                        ? orig[i].correct
                          ? "stable"
                          : "gain"
                        : orig[i].correct
                          ? "loss"
                          : "both"
                    }
                    onClick={() => {
                      explore("all");
                      setText(r.tasks[i].id);
                    }}
                  />
                ))}
              </div>
              <div className="legend">
                {["Both correct", "Recovered", "Regressed", "Both wrong"].map(
                  (x, i) => (
                    <span key={x}>
                      <i className={["stable", "gain", "loss", "both"][i]} />
                      {x}
                    </span>
                  ),
                )}
              </div>
              {candidate.regressions.length > 0 && (
                <button className="callout" onClick={() => explore("lost")}>
                  <TriangleAlert size={18} />
                  <span>
                    {
                      r.tasks.find((t) => t.id === candidate.regressions[0])
                        ?.prompt
                    }
                  </span>
                  <ChevronRight size={16} />
                </button>
              )}
            </section>
            <section className="panel">
              <div className="row">
                <h3>
                  <SlidersHorizontal size={18} />
                  Policy simulator
                </h3>
                <button
                  className="plain"
                  onClick={() => {
                    setLoss(d.policy.max_loss_pp);
                    setLimit(d.policy.max_regressions);
                    setCritical(d.policy.block_critical);
                  }}
                >
                  Reset
                </button>
              </div>
              <p>
                Preview eligibility for {name(focus)}. Saved decision stays
                fixed.
              </p>
              <label>
                Allowed accuracy loss <b>{loss} pp</b>
                <input
                  type="range"
                  min="0"
                  max="100"
                  value={loss}
                  onChange={(e) => setLoss(+e.target.value)}
                />
              </label>
              <label>
                Allowed regressions <b>{limit}</b>
                <input
                  type="range"
                  min="0"
                  max={Math.max(n, limit)}
                  value={limit}
                  onChange={(e) => setLimit(+e.target.value)}
                />
              </label>
              <label className="check">
                <input
                  type="checkbox"
                  checked={critical}
                  onChange={(e) => setCritical(e.target.checked)}
                />
                Block critical misses
              </label>
              <div className="detail">
                {simulated ? "Preview · " : ""}
                {reasons(candidate).join(" · ") || "All policy checks pass"}
              </div>
            </section>
          </div>
        </>
      )}
      {tab === 1 && (
        <section className="panel board">
          <div className="row">
            <h3>Task explorer · {tasks.length}</h3>
            <div className="controls">
              {alternatives}
              <select
                aria-label="Task filter"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                {Object.entries({
                  all: "All tasks",
                  won: "Recovered",
                  lost: "Regressions",
                  critical: "Critical tasks",
                  wrong: "Candidate errors",
                }).map(([k, x]) => (
                  <option key={k} value={k}>
                    {x}
                  </option>
                ))}
              </select>
              <input
                aria-label="Search"
                placeholder="Search tasks"
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            </div>
          </div>
          <div className="scroll">
            <table className="tasks">
              <thead>
                <tr>
                  <th>Prompt</th>
                  <th>Expected</th>
                  <th>{name(active)}</th>
                  <th>{name(focus)}</th>
                </tr>
              </thead>
              <tbody>
                {tasks.map(({ task: t, a, b }) => (
                  <tr key={t.id}>
                    <td>
                      <small>
                        {t.id} · {t.group}
                        {t.critical ? " · Critical" : ""}
                      </small>
                      {t.prompt}
                    </td>
                    <td>{t.expected}</td>
                    {[a, b].map((x, i) => (
                      <td key={i}>
                        <strong className={x.correct ? "good" : "fail"}>
                          {x.correct ? "✓ " : "× "}
                          {x.answer}
                        </strong>
                        <small>{fmt(x.ms)} ms</small>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!tasks.length && (
            <p className="foot">
              No matching tasks. Change the filter or search.
            </p>
          )}
        </section>
      )}
      {tab === 2 && (
        <section className="panel">
          <h3>
            <Scale size={19} />
            License evidence
          </h3>
          <p>
            Declared model and base licenses are checked against{" "}
            {d.policy.allowed_licenses.join(", ")}. Review the source terms and
            any restrictions before deployment.
          </p>
          {r.manifest.profiles.map((p, i) => (
            <article key={p.id}>
              <h3>{name(p.id)}</h3>
              <p>
                {rows[i].license_issues.join(" · ") ||
                  "Declared licenses match the policy"}
              </p>
              {p.cards.map((c) => (
                <a
                  key={c.repo}
                  className="card"
                  rel="noreferrer"
                  target="_blank"
                  href={
                    "https://huggingface.co/" + c.repo + "/tree/" + c.revision
                  }
                >
                  <span>
                    {c.repo}
                    <small>
                      {c.revision.slice(0, 12)}{" "}
                      {c.bases.length
                        ? " · Derived from " + c.bases.join(", ")
                        : ""}
                    </small>
                  </span>
                  <b>{c.license || "Unknown"} ↗</b>
                </a>
              ))}
            </article>
          ))}
        </section>
      )}
      {tab === 3 && (
        <section className="panel migration">
          <h3>
            <FileDiff size={19} />
            {title}
          </h3>
          <p>
            {data.patch
              ? "Review the approved change before applying. A local backup is created automatically."
              : "No patch available. A switch needs an eligible replacement and unchanged project files."}
          </p>
          {data.patch && (
            <>
              <pre>{data.patch}</pre>
              <button onClick={() => download("migration.patch", data.patch!)}>
                <Download size={16} />
                Download patch
              </button>
              <article>
                <h3>Apply from the application directory</h3>
                <p>
                  Save the exported JSON as results.json. Run the preview, then
                  apply or open a draft pull request.
                </p>
                <pre>
                  {
                    "modelswitch plan results.json\nmodelswitch apply results.json"
                  }
                </pre>
                <p>To undo, supply the backup path printed by apply.</p>
                <pre>{"modelswitch rollback PATH_TO_BACKUP"}</pre>
                <p>
                  For a draft pull request instead, preview with{" "}
                  <code>modelswitch pr results.json</code> and add{" "}
                  <code>--publish</code> when ready.
                </p>
              </article>
            </>
          )}
          {rows.map((x) => (
            <article key={x.id}>
              <b>{name(x.id)}</b>
              <p>
                {x.reasons.join(" · ") || "Eligible under the saved policy"}
              </p>
            </article>
          ))}
        </section>
      )}
    </>
  );
}
