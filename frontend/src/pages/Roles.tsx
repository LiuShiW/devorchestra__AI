import { useEffect, useState } from "react";
import { api, errorText, type Project, type Role, type TryRunPreview, type TryRunResult } from "../api";
import { ErrorLine } from "../App";

const EMPTY: Partial<Role> = {
  name: "",
  display_name: "",
  prompt: "",
  description: "",
  model: "",
  temperature: 0.3,
  tools: [],
  handoff_targets: [],
  stop_words: [],
};

export default function Roles() {
  const [roles, setRoles] = useState<Role[]>([]);
  const [tools, setTools] = useState<Record<string, string>>({});
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = () =>
    Promise.all([api.listRoles(), api.listTools()])
      .then(([list, catalog]) => {
        setRoles(list);
        setTools(catalog);
        if (!list.some((r) => r.id === selectedId)) setSelectedId(list[0]?.id ?? null);
      })
      .catch(setError);

  useEffect(() => {
    load();
  }, []);

  const create = async () => {
    setError(null);
    try {
      const role = await api.createRole({ name: `role_${Date.now().toString(36)}`, display_name: "新角色" });
      await load();
      setSelectedId(role.id);
    } catch (e) {
      setError(e);
    }
  };

  const remove = async (role: Role) => {
    if (!window.confirm(`删除角色「${role.display_name}」？`)) return;
    setError(null);
    try {
      await api.deleteRole(role.id);
      await load();
    } catch (e) {
      setError(e);
    }
  };

  const selected = roles.find((r) => r.id === selectedId);

  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-semibold">角色</h1>
        <button className="btn-primary" onClick={create}>
          新建角色
        </button>
      </div>
      <ErrorLine error={error} />
      <div className="grid grid-cols-4 gap-4">
        <ul className="space-y-1">
          {roles.map((role) => (
            <li key={role.id}>
              <button
                onClick={() => setSelectedId(role.id)}
                className={`w-full rounded-md px-3 py-2 text-left text-sm ${
                  role.id === selectedId ? "bg-indigo-50 text-indigo-700" : "hover:bg-slate-100"
                }`}
              >
                <div className="font-medium">{role.display_name}</div>
                <div className="text-xs text-slate-400">
                  {role.name}
                  {role.is_builtin && "（内置）"}
                </div>
              </button>
            </li>
          ))}
        </ul>
        <div className="col-span-3">{selected ? <RoleEditor key={selected.id} role={selected} roles={roles} tools={tools} onChanged={load} onRemove={() => remove(selected)} /> : <p className="text-sm text-slate-400">还没有角色</p>}</div>
      </div>
    </div>
  );
}

function RoleEditor({ role, roles, tools, onChanged, onRemove }: { role: Role; roles: Role[]; tools: Record<string, string>; onChanged: () => void; onRemove: () => void }) {
  const [form, setForm] = useState<Partial<Role>>(role);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [projects, setProjects] = useState<Project[]>([]);

  useEffect(() => {
    api.listProjects().then(setProjects).catch(() => setProjects([]));
  }, []);

  const set = <K extends keyof Role>(key: K, value: Role[K]) => setForm((f) => ({ ...f, [key]: value }));

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await api.updateRole(role.id, form);
      setMessage("已保存");
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="label">显示名称</label>
          <input className="input" value={form.display_name} onChange={(e) => set("display_name", e.target.value)} />
        </div>
        <div>
          <label className="label">角色名（英文，作为 Agent 名称）</label>
          <input className="input font-mono" value={form.name} onChange={(e) => set("name", e.target.value)} />
          <p className="mt-1 text-xs text-slate-500">字母开头，只允许字母、数字、下划线和连字符</p>
        </div>
      </div>
      <div>
        <label className="label">提示词</label>
        <textarea rows={12} className="input font-mono text-xs" value={form.prompt} onChange={(e) => set("prompt", e.target.value)} />
        <p className="mt-1 text-xs text-slate-500">支持变量：{"{{project.requirement}}"}、{"{{context.rag}}"}（长记忆检索结果）等</p>
      </div>
      <div className="grid grid-cols-2 gap-4">
        <div>
          <label className="label">模型（留空使用系统默认）</label>
          <input className="input font-mono" value={form.model ?? ""} onChange={(e) => set("model", e.target.value)} />
        </div>
        <div>
          <label className="label">温度：{form.temperature}</label>
          <input type="range" min={0} max={2} step={0.1} value={form.temperature} onChange={(e) => set("temperature", Number(e.target.value))} />
        </div>
      </div>
      <ListField label="交接对象（角色名）" value={form.handoff_targets ?? []} options={roles.map((r) => r.name)} onChange={(v) => set("handoff_targets", v)} />
      <ListField label="结束词" value={form.stop_words ?? []} onChange={(v) => set("stop_words", v)} />
      <div>
        <div className="label">工具</div>
        <div className="grid grid-cols-2 gap-1">
          {Object.entries(tools).map(([name, description]) => (
            <label key={name} className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={form.tools?.includes(name) ?? false}
                onChange={(e) =>
                  set("tools", e.target.checked ? [...(form.tools ?? []), name] : (form.tools ?? []).filter((t) => t !== name))
                }
              />
              <span>
                <code>{name}</code> <span className="text-xs text-slate-500">{description}</span>
              </span>
            </label>
          ))}
        </div>
      </div>
      <div className="flex items-center gap-3">
        <button className="btn-primary" onClick={save} disabled={saving}>
          保存
        </button>
        {!role.is_builtin && (
          <button className="text-sm text-red-600 hover:underline" onClick={onRemove}>
            删除角色
          </button>
        )}
        {message && <span className="text-sm text-green-700">{message}</span>}
      </div>
      <ErrorLine error={error} />
      <TryRun role={role} projects={projects} />
    </div>
  );
}

function ListField({ label, value, options, onChange }: { label: string; value: string[]; options?: string[]; onChange: (value: string[]) => void }) {
  return (
    <div>
      <div className="label">{label}</div>
      <div className="flex flex-wrap gap-2">
        {value.map((item, index) => (
          <span key={index} className="flex items-center gap-1 rounded bg-slate-100 px-2 py-0.5 text-sm">
            {item}
            <button className="text-slate-400 hover:text-red-600" onClick={() => onChange(value.filter((_, i) => i !== index))}>
              ×
            </button>
          </span>
        ))}
      </div>
      <input
        className="input mt-2 max-w-xs"
        placeholder="输入后按回车添加"
        list={options ? `${label}-options` : undefined}
        onKeyDown={(e) => {
          if (e.key !== "Enter") return;
          e.preventDefault();
          const text = e.currentTarget.value.trim();
          if (text && !value.includes(text)) onChange([...value, text]);
          e.currentTarget.value = "";
        }}
      />
      {options && (
        <datalist id={`${label}-options`}>
          {options.map((o) => (
            <option key={o} value={o} />
          ))}
        </datalist>
      )}
    </div>
  );
}

function TryRun({ role, projects }: { role: Role; projects: Project[] }) {
  const [input, setInput] = useState("你好，请介绍一下你自己");
  const [projectId, setProjectId] = useState("");
  const [preview, setPreview] = useState(false);
  const [result, setResult] = useState<TryRunResult | TryRunPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      setResult(await api.tryRun(role.id, { input, project_id: projectId ? Number(projectId) : undefined, preview }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const isPreview = (r: typeof result): r is TryRunPreview => !!r && "system_prompt" in r;

  return (
    <div className="card">
      <h3 className="mb-3 font-medium">试运行</h3>
      <div className="flex flex-wrap items-center gap-2">
        <select className="input max-w-[240px]" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
          <option value="">不关联项目</option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
        <label className="flex items-center gap-1 text-sm">
          <input type="checkbox" checked={preview} onChange={(e) => setPreview(e.target.checked)} />
          只预览提示词
        </label>
      </div>
      <textarea rows={3} className="input mt-2" value={input} onChange={(e) => setInput(e.target.value)} />
      <button className="btn-primary mt-2" onClick={run} disabled={busy}>
        {busy ? "运行中…" : preview ? "预览" : "运行"}
      </button>
      <ErrorLine error={error} />
      {result && isPreview(result) && (
        <div className="mt-3 space-y-2 text-sm">
          <div>
            工具：<code>{result.tools.join(", ") || "无"}</code>
          </div>
          {result.missing_variables.length > 0 && <div className="text-amber-700">缺少变量：{result.missing_variables.join(", ")}</div>}
          <pre className="overflow-auto rounded bg-slate-900 p-3 text-xs text-slate-100">{result.system_prompt}</pre>
        </div>
      )}
      {result && !isPreview(result) && (
        <div className="mt-3 space-y-2 text-sm">
          {result.steps.map((step, index) => (
            <details key={index} className="rounded border border-slate-200 px-3 py-2">
              <summary className="cursor-pointer">
                🔧 {step.tool}
              </summary>
              <pre className="mt-2 overflow-auto text-xs">输入：{step.input}</pre>
              <pre className="overflow-auto text-xs">输出：{step.output}</pre>
            </details>
          ))}
          <div className="whitespace-pre-wrap rounded bg-slate-50 p-3">{result.content}</div>
          <div className="text-xs text-slate-400">
            {result.stopped_by && `命中结束词：${result.stopped_by}`}
            {result.tokens_used !== null && ` · 用量 ${result.tokens_used} tokens`}
          </div>
        </div>
      )}
    </div>
  );
}
