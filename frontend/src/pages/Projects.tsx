import { useEffect, useState } from "react";
import { api, errorText, type Project } from "../api";
import { ErrorLine } from "../App";

export default function Projects() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState<unknown>(null);

  const load = () =>
    api
      .listProjects()
      .then((list) => {
        setProjects(list);
        // 当前选中的项目被删除后，退回到列表第一个。
        if (!list.some((p) => p.id === selectedId)) setSelectedId(list[0]?.id ?? null);
      })
      .catch(setError);

  useEffect(() => {
    load();
  }, []);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    try {
      const project = await api.createProject({ name, description: "" });
      setName("");
      await load();
      setSelectedId(project.id);
    } catch (e) {
      setError(e);
    }
  };

  const remove = async (project: Project) => {
    if (!window.confirm(`删除项目「${project.name}」？其工作区文件也会被删除。`)) return;
    setError(null);
    try {
      await api.deleteProject(project.id);
      await load();
    } catch (e) {
      setError(e);
    }
  };

  const selected = projects.find((p) => p.id === selectedId);

  return (
    <div>
      <h1 className="mb-4 text-xl font-semibold">项目</h1>
      <form onSubmit={create} className="mb-6 flex gap-2">
        <input className="input max-w-xs" placeholder="新项目名称" value={name} onChange={(e) => setName(e.target.value)} required />
        <button className="btn-primary">新建项目</button>
      </form>
      <ErrorLine error={error} />
      <div className="grid grid-cols-4 gap-4">
        <ul className="space-y-1">
          {projects.map((project) => (
            <li key={project.id}>
              <button
                onClick={() => setSelectedId(project.id)}
                className={`w-full rounded-md px-3 py-2 text-left text-sm ${
                  project.id === selectedId ? "bg-indigo-50 text-indigo-700" : "hover:bg-slate-100"
                }`}
              >
                <div className="font-medium">{project.name}</div>
                <div className="text-xs text-slate-400">{project.status === "archived" ? "已归档" : "进行中"}</div>
              </button>
            </li>
          ))}
          {projects.length === 0 && <li className="px-3 text-sm text-slate-400">还没有项目</li>}
        </ul>
        <div className="col-span-3">
          {selected ? <ProjectDetail key={selected.id} project={selected} onChanged={load} /> : <p className="text-sm text-slate-400">选择或新建一个项目</p>}
        </div>
      </div>
    </div>
  );
}

function ProjectDetail({ project, onChanged }: { project: Project; onChanged: () => void }) {
  const [description, setDescription] = useState(project.description);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState<unknown>(null);

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await api.updateProject(project.id, { description });
      setMessage("已保存");
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h2 className="text-lg font-medium">{project.name}</h2>
          <button
            className="text-xs text-slate-400 hover:text-red-600"
            onClick={() => {
              if (window.confirm(`删除项目「${project.name}」？其工作区文件也会被删除。`)) api.deleteProject(project.id).then(onChanged).catch(setError);
            }}
          >
            删除项目
          </button>
        </div>
        <button className="btn" onClick={() => api.updateProject(project.id, { status: project.status === "active" ? "archived" : "active" }).then(onChanged).catch(setError)}>
          {project.status === "active" ? "归档" : "恢复"}
        </button>
      </div>
      <div>
        <label className="label" htmlFor="description">
          项目需求（角色提示词里可用 {"{{project.requirement}}"} 引用）
        </label>
        <textarea id="description" rows={6} className="input font-mono" value={description} onChange={(e) => setDescription(e.target.value)} />
        <div className="mt-2 flex items-center gap-3">
          <button className="btn-primary" onClick={save} disabled={saving}>
            保存需求
          </button>
          {message && <span className="text-sm text-green-700">{message}</span>}
        </div>
        <ErrorLine error={error} />
      </div>
      <Workspace projectId={project.id} />
    </div>
  );
}

function Workspace({ projectId }: { projectId: number }) {
  const [path, setPath] = useState("");
  const [entries, setEntries] = useState<string[]>([]);
  const [content, setContent] = useState<string | null>(null);
  const [contentPath, setContentPath] = useState("");
  const [draft, setDraft] = useState("");
  const [command, setCommand] = useState("");
  const [output, setOutput] = useState("");
  const [error, setError] = useState<unknown>(null);

  const refresh = (next = path) =>
    api
      .listWorkspace(projectId, next)
      .then((list) => {
        setPath(next);
        setEntries(Array.isArray(list) ? list : []);
        setContent(null);
      })
      .catch(setError);

  useEffect(() => {
    refresh("");
  }, [projectId]);

  const open = async (entry: string) => {
    setError(null);
    const target = entry.replace(/\/$/, "");
    if (entry.endsWith("/")) {
      refresh(target);
      return;
    }
    try {
      const result = await api.listWorkspace(projectId, target);
      if (Array.isArray(result)) return;
      setContentPath(target);
      setContent(result.content);
      setDraft(result.content);
    } catch (e) {
      setError(e);
    }
  };

  const run = async () => {
    setError(null);
    setOutput("");
    try {
      const result = await api.runCommand(projectId, command);
      setOutput(`${result.ok ? "" : "[失败] "}${result.output}${result.duration ? `\n（耗时 ${result.duration.toFixed(1)}s）` : ""}`);
    } catch (e) {
      setError(e);
    }
  };

  const upload = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    try {
      const result = await api.importWorkspace(projectId, file);
      alert(`已导入 ${result.files} 个文件`);
      refresh();
    } catch (e) {
      setError(e);
    }
  };

  const exportZip = async () => {
    setError(null);
    try {
      const response = await api.exportWorkspace(projectId);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `workspace-${projectId}.zip`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div className="card">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="font-medium">工作区</h3>
        <code className="rounded bg-slate-100 px-2 py-0.5 text-xs">/{path}</code>
        <div className="ml-auto flex gap-2">
          <label className="btn cursor-pointer">
            导入 ZIP
            <input type="file" accept=".zip" className="hidden" onChange={(e) => upload(e.target.files?.[0])} />
          </label>
          <button className="btn" onClick={exportZip}>
            导出 ZIP
          </button>
            <button className="btn" onClick={() => openFile((path ? `${path}/` : "") + "README.md", "")}>
            新建文件
          </button>
        </div>
      </div>
      <ul className="mb-4 grid grid-cols-4 gap-1 text-sm">
        {path && (
          <li>
            <button className="text-slate-500 hover:underline" onClick={() => refresh(parentOf(path))}>
              ../
            </button>
          </li>
        )}
        {entries.map((entry) => (
          <li key={entry}>
            <button className="text-indigo-700 hover:underline" onClick={() => open(entry)}>
              {entry.endsWith("/") ? "📁" : "📄"} {entry.split("/").pop()}
            </button>
          </li>
        ))}
        {entries.length === 0 && <li className="text-slate-400">空目录</li>}
      </ul>
      <div className="grid grid-cols-2 gap-4">
        <div>
          {content !== null ? (
            <div>
              <div className="mb-2 flex items-center gap-2 text-sm">
                <span className="font-medium">{contentPath}</span>
                <button
                  className="btn"
                  onClick={() =>
                    api
                      .writeFile(projectId, contentPath, draft)
                      .then(() => setContent(draft))
                      .catch(setError)
                  }
                >
                  保存
                </button>
              </div>
              <pre className="whitespace-pre-wrap font-mono text-xs">{content}</pre>
            </div>
          ) : (
            <p className="text-sm text-slate-400">点击文件查看或编辑内容</p>
          )}
        </div>
        <div>
          <label className="label" htmlFor="command">
            执行命令（服务端沙箱白名单）
          </label>
          <input id="command" className="input font-mono" value={command} onChange={(e) => setCommand(e.target.value)} onKeyDown={(e) => e.key === "Enter" && run()} placeholder="例如：python --version" />
          <button className="btn mt-2" onClick={run}>
            运行
          </button>
          {output && <pre className="mt-3 max-h-64 overflow-auto rounded bg-slate-900 p-3 text-xs text-slate-100">{output}</pre>}
        </div>
      </div>
      <ErrorLine error={error} />
    </div>
  );

  function openFile(target: string, initial: string) {
    setContentPath(target);
    setContent(initial);
    setDraft(initial);
  }
}

function joinPath(base: string, entry: string): string {
  const full = `${base}/${entry}`.replace(/\/{2,}/g, "/");
  return full.startsWith("/") ? full.slice(1) : full;
}

function parentOf(path: string): string {
  const index = path.lastIndexOf("/");
  return index === -1 ? "" : path.slice(0, index);
}
