import { useEffect, useState } from "react";
import { api, errorText, type Workflow, type WorkflowDefinition, type WorkflowNode, type WorkflowVersion } from "../api";
import { ErrorLine } from "../App";

const TYPES: WorkflowNode["type"][] = ["role", "parallel", "human", "condition", "end"];
const TYPE_LABEL: Record<WorkflowNode["type"], string> = {
  role: "角色",
  parallel: "并行",
  human: "人工介入",
  condition: "条件",
  end: "结束",
};

const STARTER: WorkflowDefinition = {
  start: "start",
  nodes: [
    { id: "start", type: "role", role_id: 0, next: ["end"] },
    { id: "end", type: "end" },
  ],
};

export default function Workflows({ onRun }: { onRun: (workflowId: number) => void }) {
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = () =>
    api
      .listWorkflows()
      .then((list) => {
        setWorkflows(list);
        if (!list.some((w) => w.id === selectedId)) setSelectedId(list[0]?.id ?? null);
      })
      .catch(setError);

  useEffect(() => {
    load();
  }, []);

  const create = async () => {
    setError(null);
    try {
      const workflow = await api.createWorkflow({ name: "新工作流", description: "", definition: STARTER });
      await load();
      setSelectedId(workflow.id);
    } catch (e) {
      setError(e);
    }
  };

  const remove = async (workflow: Workflow) => {
    if (!window.confirm(`删除工作流「${workflow.name}」？`)) return;
    setError(null);
    try {
      await api.deleteWorkflow(workflow.id);
      await load();
    } catch (e) {
      setError(e);
    }
  };

  const selected = workflows.find((w) => w.id === selectedId);

  return (
    <div>
      <div className="mb-4 flex items-center justify-between">
        <h1 className="text-xl font-semibold">工作流</h1>
        <button className="btn-primary" onClick={create}>
          新建工作流
        </button>
      </div>
      <ErrorLine error={error} />
      <div className="grid grid-cols-4 gap-4">
        <ul className="space-y-1">
          {workflows.map((workflow) => (
            <li key={workflow.id}>
              <button
                onClick={() => setSelectedId(workflow.id)}
                className={`w-full rounded-md px-3 py-2 text-left text-sm ${
                  workflow.id === selectedId ? "bg-indigo-50 text-indigo-700" : "hover:bg-slate-100"
                }`}
              >
                <div className="font-medium">{workflow.name}</div>
                <div className="text-xs text-slate-400">当前版本 v{workflow.current_version}</div>
              </button>
            </li>
          ))}
        </ul>
        <div className="col-span-3">
          {selected ? <WorkflowEditor key={selected.id} workflow={selected} onChanged={load} onRun={() => onRun(selected.id)} onRemove={() => remove(selected)} /> : <p className="text-sm text-slate-400">还没有工作流</p>}
        </div>
      </div>
    </div>
  );
}

function WorkflowEditor({ workflow, onChanged, onRun, onRemove }: { workflow: Workflow; onChanged: () => void; onRun: () => void; onRemove: () => void }) {
  const [definition, setDefinition] = useState<WorkflowDefinition>(STARTER);
  const [name, setName] = useState(workflow.name);
  const [description, setDescription] = useState(workflow.description);
  const [versions, setVersions] = useState<WorkflowVersion[]>([]);
  const [roles, setRoles] = useState<{ id: number; display_name: string }[]>([]);
  const [jsonMode, setJsonMode] = useState(false);
  const [jsonText, setJsonText] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  // 载入最新版本的定义和角色列表。
  useEffect(() => {
    api
      .listVersions(workflow.id)
      .then((list) => {
        setVersions(list);
        const latest = list.find((v) => v.version === workflow.current_version) ?? list[list.length - 1];
        if (latest) setDefinition(latest.definition);
      })
      .catch(setError);
    api
      .listRoles()
      .then((list) => setRoles(list.map((r) => ({ id: r.id, display_name: r.display_name }))))
      .catch(() => setRoles([]));
  }, [workflow.id, workflow.current_version]);

  const save = async () => {
    setBusy(true);
    setError(null);
    setMessage("");
    try {
      if (name !== workflow.name || description !== workflow.description) await api.updateWorkflow(workflow.id, { name, description });
      const version = await api.saveVersion(workflow.id, definition);
      setMessage(`已保存为 v${version.version}`);
      onChanged();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const toggleJson = () => {
    if (!jsonMode) {
      setJsonText(JSON.stringify(definition, null, 2));
      setJsonMode(true);
    } else {
      // 切回表单前校验 JSON，写错了留在 JSON 模式让用户修正。
      try {
        setDefinition(JSON.parse(jsonText) as WorkflowDefinition);
        setJsonMode(false);
        setError(null);
      } catch (e) {
        setError(new Error(`JSON 格式有误：${errorText(e)}`));
      }
    }
  };

  const update = (nodes: WorkflowNode[]) => setDefinition((d) => ({ ...d, nodes }));

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between">
        <div className="flex-1 space-y-2 pr-4">
          <input className="input text-lg font-medium" value={name} onChange={(e) => setName(e.target.value)} />
          <textarea rows={2} className="input" placeholder="工作流说明" value={description} onChange={(e) => setDescription(e.target.value)} />
        </div>
        <button className="btn" onClick={onRemove}>
          删除工作流
        </button>
      </div>

      {jsonMode ? (
        <textarea rows={28} className="input font-mono text-xs" value={jsonText} onChange={(e) => setJsonText(e.target.value)} />
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <label className="label m-0">起始节点</label>
            <select className="input max-w-[240px]" value={definition.start} onChange={(e) => setDefinition((d) => ({ ...d, start: e.target.value }))}>
              {definition.nodes.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.id}
                </option>
              ))}
            </select>
            <button
              className="btn"
              onClick={() =>
                update([
                  ...definition.nodes,
                  { id: `node_${definition.nodes.length + 1}`, type: "role", role_id: roles[0]?.id ?? 0, next: definition.nodes.filter((n) => n.type === "end").map((n) => n.id) },
                ])
              }
            >
              添加节点
            </button>
          </div>
          {definition.nodes.map((node, index) => (
            <NodeEditor
              key={node.id}
              node={node}
              nodes={definition.nodes}
              roles={roles}
              onChange={(next) => update(definition.nodes.map((n) => (n.id === node.id ? next : n)))}
              onRemove={() => {
                if (definition.nodes.length <= 1) return;
                const rest = definition.nodes.filter((n) => n.id !== node.id);
                update(rest.map((n) => relink(n, node.id)));
                if (definition.start === node.id) setDefinition((d) => ({ ...d, start: rest[0].id }));
              }}
            />
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <button className="btn-primary" onClick={save} disabled={busy}>
          保存为新版本
        </button>
        <button className="btn" onClick={toggleJson}>
          {jsonMode ? "完成并切回表单" : "编辑 JSON"}
        </button>
        <button className="btn" onClick={onRun}>
          去运行
        </button>
        {message && <span className="text-sm text-green-700">{message}</span>}
      </div>
      <ErrorLine error={error} />

      <div>
        <h3 className="mb-2 font-medium">历史版本</h3>
        <ul className="grid grid-cols-6 gap-2 text-sm">
          {[...versions].reverse().map((v) => (
            <li key={v.id}>
              <button
                className="w-full rounded-md border border-slate-200 px-2 py-1 hover:bg-slate-100"
                title="点击载入该版本的定义"
                onClick={() => {
                  setDefinition(v.definition);
                  setMessage(`已载入 v${v.version}，保存后生成新版本`);
                }}
              >
                v{v.version}
              </button>
            </li>
          ))}
          {versions.length === 0 && <li className="text-slate-400">暂无</li>}
        </ul>
      </div>
      <p className="text-xs text-slate-500">
        保存会生成新版本；运行记录绑定具体版本，修改工作流不影响进行中的运行。条件节点命中规则后跳转到对应节点，同一分支超过回退轮数上限时走默认分支。
      </p>
    </div>
  );
}

function NodeEditor({ node, nodes, roles, onChange, onRemove }: { node: WorkflowNode; nodes: WorkflowNode[]; roles: { id: number; display_name: string }[]; onChange: (node: WorkflowNode) => void; onRemove: () => void }) {
  const set = <K extends keyof WorkflowNode>(key: K, value: WorkflowNode[K]) => onChange({ ...node, [key]: value });
  const others = nodes.filter((n) => n.id !== node.id);

  const targetSelect = (value: string | null | undefined, onChangeValue: (v: string | null) => void) => (
    <select className="input" value={value ?? ""} onChange={(e) => onChangeValue(e.target.value || null)}>
      <option value="">（结束）</option>
      {others.map((n) => (
        <option key={n.id} value={n.id}>
          {n.id}（{TYPE_LABEL[n.type]}）
        </option>
      ))}
    </select>
  );

  const toggleIn = (list: string[] | undefined, id: string) => (list?.includes(id) ? list.filter((x) => x !== id) : [...(list ?? []), id]);

  return (
    <div className="card">
      <div className="mb-3 flex items-center gap-2">
        <input className="input max-w-[200px] font-mono" value={node.id} onChange={(e) => onChange({ ...node, id: e.target.value })} />
        <select className="input max-w-[160px]" value={node.type} onChange={(e) => onChange({ id: node.id, type: e.target.value as WorkflowNode["type"] })}>
          {TYPES.map((t) => (
            <option key={t} value={t}>
              {TYPE_LABEL[t]}
            </option>
          ))}
        </select>
        <span className="text-xs text-slate-400">#{node.id}</span>
        <button className="ml-auto text-sm text-red-600 hover:underline" onClick={onRemove}>
          删除节点
        </button>
      </div>

      {node.type === "role" && (
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label">执行的角色</label>
            <select className="input" value={node.role_id ?? 0} onChange={(e) => set("role_id", Number(e.target.value))}>
              <option value={0}>请选择</option>
              {roles.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.display_name}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">连线到（可多选；多个时按输出里提到的角色交接）</label>
            <div className="flex flex-wrap gap-2 text-sm">
              {others.map((n) => (
                <label key={n.id} className="flex items-center gap-1">
                  <input type="checkbox" checked={node.next?.includes(n.id) ?? false} onChange={() => set("next", toggleIn(node.next, n.id))} />
                  {n.id}
                </label>
              ))}
            </div>
          </div>
        </div>
      )}

      {node.type === "human" && (
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label">提示语</label>
            <input className="input" value={node.prompt ?? ""} onChange={(e) => set("prompt", e.target.value)} />
          </div>
          <div>
            <label className="label">连线到</label>
            {targetSelect(node.next?.[0], (v) => set("next", v ? [v] : []))}
          </div>
        </div>
      )}

      {node.type === "condition" && (
        <div className="space-y-2">
          <div className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
            <span className="text-xs text-slate-500">上一角色的输出包含</span>
            <span className="text-xs text-slate-500">跳转到</span>
            <span />
          </div>
          {(node.rules ?? []).map((rule, index) => (
            <div key={index} className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
              <input
                className="input"
                value={rule.contains}
                onChange={(e) => {
                  const rules = [...(node.rules ?? [])];
                  rules[index] = { ...rules[index], contains: e.target.value };
                  set("rules", rules);
                }}
              />
              {targetSelect(rule.goto, (v) => {
                const rules = [...(node.rules ?? [])];
                rules[index] = { ...rules[index], goto: v ?? "" };
                set("rules", rules);
              })}
              <button className="btn" onClick={() => set("rules", (node.rules ?? []).filter((_, i) => i !== index))}>
                删除
              </button>
            </div>
          ))}
          <div className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
            <button className="btn justify-self-start" onClick={() => set("rules", [...(node.rules ?? []), { contains: "", goto: "" }])}>
              添加规则
            </button>
            <div>
              <label className="label">默认分支</label>
              {targetSelect(node.default_goto ?? null, (v) => set("default_goto", v))}
            </div>
            <div>
              <label className="label">回退上限</label>
              <input type="number" min={0} className="input w-24" value={node.max_rounds ?? 2} onChange={(e) => set("max_rounds", Number(e.target.value))} />
            </div>
          </div>
        </div>
      )}

      {node.type === "parallel" && (
        <div className="space-y-2">
          <p className="text-xs text-slate-500">每条分支是一串顺序执行的节点，各分支并行执行，全部结束后汇合。</p>
          {(node.branches ?? []).map((branch, index) => (
            <div key={index} className="flex items-center gap-2">
              <input
                className="input font-mono"
                placeholder="节点 id，用逗号分隔，例如：writer,reviewer"
                value={branch.join(",")}
                onChange={(e) => {
                  const branches = [...(node.branches ?? [])];
                  branches[index] = e.target.value.split(",").map((s) => s.trim()).filter(Boolean);
                  set("branches", branches);
                }}
              />
              <button className="btn" onClick={() => set("branches", (node.branches ?? []).filter((_, i) => i !== index))}>
                删除
              </button>
            </div>
          ))}
          <div className="flex items-center gap-2">
            <button className="btn" onClick={() => set("branches", [...(node.branches ?? []), []])}>
              添加分支
            </button>
            <div className="flex-1">
              <label className="label">全部完成后连线到</label>
              {targetSelect(node.next?.[0], (v) => set("next", v ? [v] : []))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/** 删除节点后，把指向它的连线清掉，避免保存时报「指向不存在的节点」。 */
function relink(node: WorkflowNode, removedId: string): WorkflowNode {
  const result: WorkflowNode = { ...node };
  if (result.next) result.next = result.next.filter((id) => id !== removedId);
  if (result.default_goto === removedId) result.default_goto = null;
  if (result.rules) result.rules = result.rules.map((r) => (r.goto === removedId ? { ...r, goto: "" } : r));
  return result;
}
