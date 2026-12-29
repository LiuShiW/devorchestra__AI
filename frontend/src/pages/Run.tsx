import { useEffect, useRef, useState } from "react";
import { api, subscribe, type Project, type Run, type RunEvent, type Workflow } from "../api";
import { ErrorLine } from "../App";

interface TimelineItem {
  seq: number;
  kind: string;
  title: string;
  body: string;
  detail?: string;
}

const ICON: Record<string, string> = { role: "🤖", parallel: "⑂", human: "✋", condition: "⑂", end: "🏁" };

/** 把事件整理成时间线上的一条。 */
function toItem(event: RunEvent): TimelineItem {
  const d = event.data as Record<string, unknown>;
  switch (event.type) {
    case "run_started":
      return { seq: event.seq, kind: "info", title: d.resumed ? "继续运行" : "运行开始", body: "" };
    case "retrieval": {
      const hits = (d.hits as { key: string; score: number }[]) ?? [];
      return {
        seq: event.seq,
        kind: "info",
        title: "已检索项目记忆",
        body: `${hits.length} 段`,
        detail: hits.map((h) => `${h.key}（相关度 ${h.score.toFixed(2)}）`).join("\n") + (d.degraded ? "\n检索失败，已降级为截断" : ""),
      };
    }
    case "node_started":
      return {
        seq: event.seq,
        kind: "node",
        title: `${ICON[String(d.node_type)] ?? "•"} ${String(d.display_name ?? d.node)}`,
        body: d.node_type === "parallel" ? `并行 ${String(d.branches)} 条分支` : "",
      };
    case "turn":
      return { seq: event.seq, kind: String(d.role) === "user" ? "user" : "turn", title: String(d.display_name ?? d.role), body: String(d.content ?? "") };
    case "tool_call":
      return { seq: event.seq, kind: "tool", title: `🔧 ${String(d.tool)}`, body: String(d.input ?? "") };
    case "tool_result":
      return { seq: event.seq, kind: "tool", title: `↳ ${String(d.tool)}`, body: String(d.output ?? "") };
    case "branch":
      return { seq: event.seq, kind: "info", title: `条件节点 ${String(d.node)} → ${String(d.goto) || "结束"}`, body: "" };
    case "run_interrupted":
      return { seq: event.seq, kind: "wait", title: "等待你的输入", body: String(d.prompt ?? "") };
    case "run_finished":
      return { seq: event.seq, kind: String(d.status) === "completed" ? "ok" : "warn", title: "运行结束", body: `状态：${String(d.status)}` };
    case "run_failed":
      return { seq: event.seq, kind: "err", title: "运行失败", body: String(d.error ?? "") };
    default:
      return { seq: event.seq, kind: "info", title: event.type, body: JSON.stringify(d) };
  }
}

export default function RunPage({ initialWorkflowId }: { initialWorkflowId: number | null }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [projectId, setProjectId] = useState("");
  const [workflowId, setWorkflowId] = useState(String(initialWorkflowId ?? ""));
  const [version, setVersion] = useState("");
  const [versions, setVersions] = useState<number[]>([]);
  const [input, setInput] = useState("");
  const [runs, setRuns] = useState<Run[]>([]);
  const [items, setItems] = useState<TimelineItem[]>([]);
  const [runId, setRunId] = useState<number | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const closeRef = useRef<() => void>(() => {});
  const bottomRef = useRef<HTMLDivElement>(null);

  const loadRuns = (projectId: number) => api.listRuns(projectId).then(setRuns).catch(setError);

  useEffect(() => {
    api.listProjects().then((p) => {
      setProjects(p);
      const first = Number(p[0]?.id ?? 0);
      setProjectId((current) => current || String(first));
      loadRuns(first);
    });
    api.listWorkflows().then((w) => {
      setWorkflows(w);
      setWorkflowId((current) => current || String(w[0]?.id ?? ""));
    });
    return () => closeRef.current();
  }, []);

  // 选择工作流后载入它的版本号。
  useEffect(() => {
    if (!workflowId) return;
    api
      .listVersions(Number(workflowId))
      .then((list) => {
        setVersions(list.map((v) => v.version).reverse());
        setVersion(String(list[list.length - 1]?.version ?? ""));
      })
      .catch(setError);
  }, [workflowId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "nearest" });
  }, [items]);

  const listen = (id: number) => {
    closeRef.current();
    setRunId(id);
    setStatus("running");
    setItems([]);
    const close = subscribe(
      id,
      (event) => {
        setItems((prev) => (prev.some((i) => i.seq === event.seq) ? prev : [...prev, toItem(event)]));
        if (event.type === "run_interrupted") setStatus("interrupted");
        if (event.type === "run_finished" || event.type === "run_failed") {
          setStatus("finished");
          close();
          loadRuns(Number(projectId));
        }
      },
      () => {
        // 服务端在运行结束后会关闭连接；其余情况 EventSource 会自动带 Last-Event-ID 重连。
        if (status === "finished") close();
      },
  );
    closeRef.current = close;
  };

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      const run = await api.startRun({ project_id: Number(projectId), workflow_id: Number(workflowId), version: version ? Number(version) : undefined, input: input || undefined });
      listen(run.id);
      loadRuns(Number(projectId));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const resume = async () => {
    if (!runId) return;
    setBusy(true);
    setError(null);
    try {
      await api.resumeRun(runId, input);
      setInput("");
      listen(runId);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const openHistory = async (run: Run) => {
    setError(null);
    try {
      const detail = await api.getRun(run.id);
      setItems(
        detail.turns.map((turn, index) => ({ seq: index, kind: turn.role === "user" ? "user" : "turn", title: turn.display_name, body: turn.content })),
      );
      setRunId(run.id);
      setStatus(detail.status === "interrupted" ? "interrupted" : "finished");
      if (detail.status === "running" || detail.status === "interrupted") listen(run.id);
      else closeRef.current();
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div>
      <h1 className="mb-4 text-xl font-semibold">工作台</h1>
      <div className="grid grid-cols-4 gap-4">
        <div className="space-y-4">
          <div className="card space-y-3">
            <div>
              <label className="label">项目</label>
              <select className="input" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">工作流</label>
              <select className="input" value={workflowId} onChange={(e) => setWorkflowId(e.target.value)}>
                {workflows.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name}（v{w.current_version}）
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">版本</label>
              <select className="input" value={version} onChange={(e) => setVersion(e.target.value)}>
                {versions.map((v) => (
                  <option key={v} value={v}>
                    v{v}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="label">输入（留空则使用项目需求）</label>
              <textarea rows={4} className="input" value={input} onChange={(e) => setInput(e.target.value)} />
            </div>
            <button className="btn-primary w-full" onClick={start} disabled={busy || !projectId || !workflowId}>
              开始运行
            </button>
            <ErrorLine error={error} />
          </div>

          <div className="card">
            <h3 className="mb-2 font-medium">历史运行</h3>
            <ul className="max-h-80 space-y-1 overflow-auto text-sm">
              {[...runs].reverse().map((run) => (
                <li key={run.id}>
                  <button onClick={() => openHistory(run)} className="flex w-full items-center justify-between rounded px-2 py-1 hover:bg-slate-100">
                    <span>
                      #{run.id} {workflows.find((w) => w.id === run.workflow_id)?.name ?? `工作流 ${run.workflow_id}`}
                    </span>
                    <StatusBadge status={run.status} />
                  </button>
                </li>
              ))}
              {runs.length === 0 && <li className="text-slate-400">还没有运行</li>}
            </ul>
          </div>
        </div>

        <div className="col-span-3">
          <div className="card flex min-h-[480px] flex-col">
            <div className="mb-3 flex items-center gap-2">
              <h3 className="font-medium">运行时间线</h3>
              {runId && <span className="text-sm text-slate-400">运行 #{runId}</span>}
              {runId && <StatusBadge status={status || "running"} />}
            </div>
            <div className="flex-1 space-y-2 overflow-auto">
              {items.length === 0 && <p className="text-sm text-slate-400">选择项目和工作流后开始运行，进度会实时显示在这里</p>}
              {items.map((item) => (
                <TimelineRow key={item.seq} item={item} />
              ))}
              <div ref={bottomRef} />
            </div>
            {status === "interrupted" && (
              <div className="mt-3 space-y-2 border-t border-amber-200 pt-3">
                <p className="text-sm text-amber-800">运行已暂停，等待你的输入：</p>
                <textarea rows={3} className="input" value={input} onChange={(e) => setInput(e.target.value)} />
                <button className="btn-primary" onClick={resume} disabled={busy || !input.trim()}>
                  提交并继续
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function TimelineRow({ item }: { item: TimelineItem }) {
  const [open, setOpen] = useState(false);
  if (item.kind === "info") {
    return <div className="text-xs text-slate-400">— {item.title}{item.detail && `：${item.detail.split("\n")[0]}`}</div>;
  }
  const tone: Record<string, string> = {
    node: "bg-slate-100 text-slate-700",
    turn: "bg-white border border-slate-200",
    user: "bg-indigo-50 border border-indigo-100",
    tool: "bg-slate-50 text-slate-600 text-xs",
    wait: "bg-amber-50 border border-amber-200",
    ok: "bg-green-50 text-green-800",
    warn: "bg-amber-50 text-amber-800",
    err: "bg-red-50 text-red-700",
  };
  const long = item.body.length > 300;
  return (
    <div className={`rounded-md px-3 py-2 text-sm ${tone[item.kind] ?? ""}`}>
      <div className="mb-0.5 text-xs font-medium text-slate-500">{item.title}</div>
      {item.body && (
        <pre className={`whitespace-pre-wrap font-mono ${long && !open ? "max-h-40 overflow-hidden" : ""}`} onClick={() => long && setOpen(!open)}>
          {item.body}
        </pre>
      )}
      {long && <button className="text-xs text-indigo-600 hover:underline" onClick={() => setOpen(!open)}>{open ? "收起" : "展开全文"}</button>}
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const label: Record<string, string> = {
    running: "运行中",
    completed: "已完成",
    failed: "失败",
    interrupted: "等待输入",
    loop_detected: "检测到循环",
    step_limit: "步数超限",
  };
  const color: Record<string, string> = {
    running: "bg-blue-100 text-blue-700",
    completed: "bg-green-100 text-green-700",
    failed: "bg-red-100 text-red-700",
    interrupted: "bg-amber-100 text-amber-700",
  };
  return <span className={`rounded px-2 py-0.5 text-xs ${color[status] ?? "bg-slate-100 text-slate-600"}`}>{label[status] ?? status}</span>;
}
