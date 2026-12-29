import { useEffect, useState } from "react";
import { api, type Run } from "../api";
import { ErrorLine } from "../App";

export default function Knowledge() {
  const [runs, setRuns] = useState<Run[]>([]);
  const [error, setError] = useState<unknown>(null);

  // 项目记忆来自已完成运行的对话；这里列出它们，方便确认哪些内容会参与检索。
  useEffect(() => {
    let cancelled = false;
    api.listProjects().then(async (projects) => {
      const lists = await Promise.all(projects.map((p) => api.listRuns(p.id)));
      if (!cancelled) setRuns(lists.flat().filter((r) => r.status === "completed"));
    }).catch((e) => !cancelled && setError(e));
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div>
      <h1 className="mb-4 text-xl font-semibold">知识库</h1>
      <div className="card mb-4 text-sm text-slate-600">
        目前参与检索的项目记忆来自各项目已完成运行的对话。运行时，3000 字以内的记忆整段保留，更长的记忆会切片后按与本次需求的相关度取最相关的 5 段，一并交给角色。
        <br />
        文件上传与文档导入尚未接入。
      </div>
      <ErrorLine error={error} />
      <h2 className="mb-2 font-medium">可被检索的运行记录</h2>
      <ul className="space-y-2 text-sm">
        {runs.map((run) => (
          <li key={run.id} className="card">
            <div className="mb-1 text-xs text-slate-400">
              运行 #{run.id} · 项目 {run.project_id} · 工作流 {run.workflow_id} · v{run.version}
            </div>
            {run.turns
              .filter((t) => t.role !== "user")
              .map((turn, index) => (
                <details key={index} className="mt-1">
                  <summary className="cursor-pointer text-indigo-700">{turn.display_name}</summary>
                  <pre className="mt-1 whitespace-pre-wrap text-xs">{turn.content}</pre>
                </details>
              ))}
          </li>
        ))}
        {runs.length === 0 && <li className="text-slate-400">还没有已完成的运行</li>}
      </ul>
    </div>
  );
}
