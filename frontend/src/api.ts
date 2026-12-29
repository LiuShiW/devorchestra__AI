// 与后端接口一一对应的类型定义和请求封装。

export interface User {
  id: number;
  username: string;
}

export interface Project {
  id: number;
  name: string;
  description: string;
  status: "active" | "archived";
  created_at: string;
  updated_at: string;
}

export interface Role {
  id: number;
  name: string;
  display_name: string;
  prompt: string;
  description: string;
  model: string;
  temperature: number;
  tools: string[];
  handoff_targets: string[];
  stop_words: string[];
  user_id: number;
  is_builtin: boolean;
}

export interface ToolStep {
  tool: string;
  input: string;
  output: string;
}

export interface TryRunResult {
  content: string;
  steps: ToolStep[];
  stopped_by: string | null;
  tokens_used: number | null;
}

export interface TryRunPreview {
  system_prompt: string;
  tools: string[];
  missing_variables: string[];
}

/** 工作流节点。字段按类型使用，详见后端 app/graph/compiler.py。 */
export interface WorkflowNode {
  id: string;
  type: "role" | "parallel" | "human" | "condition" | "end";
  /** role 节点：执行的角色。 */
  role_id?: number;
  /** role 节点：连线指向的下一批节点。 */
  next?: string[];
  /** human 节点：给用户的提示语。 */
  prompt?: string;
  /** parallel 节点：并行执行的分支，每个分支是一段节点列表。 */
  branches?: string[][];
  /** condition 节点：分支规则和回退轮数上限。 */
  rules?: { contains: string; goto: string }[];
  default_goto?: string | null;
  max_rounds?: number;
}

export interface WorkflowDefinition {
  start: string;
  nodes: WorkflowNode[];
}

export interface Workflow {
  id: number;
  name: string;
  description: string;
  current_version: number;
  created_at: string;
  updated_at: string;
}

export interface WorkflowVersion {
  id: number;
  workflow_id: number;
  version: number;
  definition: WorkflowDefinition;
  created_at: string;
}

export interface Run {
  id: number;
  project_id: number;
  workflow_id: number;
  workflow_version_id: number;
  version: number;
  status: string;
  turns: { role: string; display_name: string; content: string }[];
  pending_prompt: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface RunEvent {
  run_id: number;
  seq: number;
  type: string;
  data: Record<string, unknown>;
}

const TOKEN_KEY = "devorchestra.token";

export const auth = {
  get token() {
    return localStorage.getItem(TOKEN_KEY) ?? "";
  },
  set token(value: string) {
    if (value) localStorage.setItem(TOKEN_KEY, value);
    else localStorage.removeItem(TOKEN_KEY);
  },
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** 把后端的校验错误（422）整理成一行可读的文字。 */
function describe(status: number, body: unknown): string {
  if (Array.isArray((body as { detail?: unknown })?.detail)) {
    const items = (body as { detail: { loc: (string | number)[]; msg: string }[] }).detail;
    return items.map((d) => `${d.loc.slice(1).join(".")}：${d.msg}`).join("；");
  }
  const detail = (body as { detail?: unknown })?.detail;
  return typeof detail === "string" ? detail : `请求失败（HTTP ${status}）`;
}

export async function request<T>(method: string, path: string, body?: unknown, raw?: false): Promise<T>;
export async function request<T>(method: string, path: string, body?: unknown, raw?: true): Promise<Response>;
export async function request<T>(method: string, path: string, body?: unknown, raw = false): Promise<T | Response> {
  const headers: Record<string, string> = {};
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const response = await fetch(`/api${path}`, { method, headers, body: payload });
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  const parsed = text ? JSON.parse(text) : null;
  if (raw) return response;
  if (!response.ok) throw new ApiError(response.status, describe(response.status, parsed));
  return parsed as T;
}

export const api = {
  register: (username: string, password: string) =>
    request<{ access_token: string; user: User }>("POST", "/auth/register", { username, password }),
  login: (username: string, password: string) =>
    request<{ access_token: string; user: User }>("POST", "/auth/login", { username, password }),
  me: () => request<User>("GET", "/auth/me"),
  health: () => request<{ status: string; database: string }>("GET", "/health"),

  listProjects: () => request<Project[]>("GET", "/projects"),
  createProject: (body: { name: string; description: string }) => request<Project>("POST", "/projects", body),
  updateProject: (id: number, body: Partial<{ name: string; description: string; status: string }>) =>
    request<Project>("PATCH", `/projects/${id}`, body),
  deleteProject: (id: number) => request<void>("DELETE", `/projects/${id}`),
  listWorkspace: (id: number, path = "") => request<string[] | { path: string; content: string }>("GET", `/projects/${id}/workspace/files?path=${encodeURIComponent(path)}`),
  writeFile: (id: number, path: string, content: string) =>
    request<{ path: string; status: string }>("PUT", `/projects/${id}/workspace/files`, { path, content }),
  runCommand: (id: number, command: string) =>
    request<{ ok: boolean; output: string; duration: number }>("POST", `/projects/${id}/workspace/cmd`, { command }),
  importWorkspace: (id: number, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ files: number }>("POST", `/projects/${id}/workspace/import`, form);
  },
  exportWorkspace: (id: number) => request<Response>("GET", `/projects/${id}/workspace/export`, undefined, true),

  listRoles: () => request<Role[]>("GET", "/roles"),
  listTools: () => request<Record<string, string>>("GET", "/roles/tools"),
  createRole: (body: Partial<Role> & { name: string; display_name: string }) => request<Role>("POST", "/roles", body),
  updateRole: (id: number, body: Partial<Role>) => request<Role>("PATCH", `/roles/${id}`, body),
  deleteRole: (id: number) => request<void>("DELETE", `/roles/${id}`),
  tryRun: (id: number, body: { input: string; project_id?: number; preview?: boolean }) =>
    request<TryRunResult | TryRunPreview>("POST", `/roles/${id}/try-run`, body),

  listWorkflows: () => request<Workflow[]>("GET", "/workflows"),
  createWorkflow: (body: { name: string; description: string; definition: WorkflowDefinition }) =>
    request<Workflow>("POST", "/workflows", body),
  updateWorkflow: (id: number, body: { name?: string; description?: string }) => request<Workflow>("PATCH", `/workflows/${id}`, body),
  deleteWorkflow: (id: number) => request<void>("DELETE", `/workflows/${id}`),
  getWorkflow: (id: number) => request<Workflow>("GET", `/workflows/${id}`),
  listVersions: (id: number) => request<WorkflowVersion[]>("GET", `/workflows/${id}/versions`),
  saveVersion: (id: number, definition: WorkflowDefinition) =>
    request<WorkflowVersion>("POST", `/workflows/${id}/versions`, { definition }),
  listRuns: (projectId: number) => request<Run[]>("GET", `/workflows/runs?project_id=${projectId}`),
  getRun: (id: number) => request<Run>("GET", `/workflows/runs/${id}`),
  startRun: (body: { project_id: number; workflow_id: number; version?: number; input?: string }) =>
    request<Run>("POST", "/workflows/runs", { ...body, stream: true }),
  resumeRun: (id: number, input: string) => request<Run>("POST", `/workflows/runs/${id}/resume`, { input, stream: true }),
};

/** 订阅一次运行的事件流。浏览器 EventSource 不能带请求头，所以令牌放在查询参数里。 */
export function subscribe(runId: number, onEvent: (event: RunEvent) => void, onError: () => void): () => void {
  const source = new EventSource(`/api/workflows/runs/${runId}/events?token=${encodeURIComponent(auth.token)}`);
  const types = ["run_started", "retrieval", "node_started", "tool_call", "tool_result", "turn", "branch", "run_interrupted", "run_finished", "run_failed"];
  for (const type of types) {
    source.addEventListener(type, (message) => {
      try {
        onEvent(JSON.parse((message as MessageEvent).data) as RunEvent);
      } catch {
        /* 忽略无法解析的事件 */
      }
    });
  }
  source.onerror = () => {
    // 运行结束后服务端会关闭连接，EventSource 会自动重连；由调用方决定是否还需要继续订阅。
    onError();
  };
  return () => source.close();
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return String(error);
}
