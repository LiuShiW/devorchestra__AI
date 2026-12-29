import { useEffect, useState } from "react";
import { api, auth, errorText, type User } from "./api";
import Login from "./pages/Login";
import Projects from "./pages/Projects";
import Roles from "./pages/Roles";
import Workflows from "./pages/Workflows";
import RunPage from "./pages/Run";
import Knowledge from "./pages/Knowledge";
import Settings from "./pages/Settings";

type Page = "projects" | "roles" | "workflows" | "run" | "knowledge" | "settings";

const NAV: { key: Page; label: string }[] = [
  { key: "projects", label: "项目" },
  { key: "roles", label: "角色" },
  { key: "workflows", label: "工作流" },
  { key: "run", label: "工作台" },
  { key: "knowledge", label: "知识库" },
  { key: "settings", label: "设置" },
];

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(Boolean(auth.token));
  const [page, setPage] = useState<Page>("projects");
  const [error, setError] = useState("");
  const [runTarget, setRunTarget] = useState<number | null>(null);

  // 启动时用令牌换取用户信息：令牌失效则回到登录页。
  useEffect(() => {
    if (!auth.token) return;
    api
      .me()
      .then(setUser)
      .catch(() => {
        auth.token = "";
        setError("登录已失效，请重新登录");
      })
      .finally(() => setChecking(false));
  }, []);

  const logout = () => {
    auth.token = "";
    setUser(null);
  };

  if (checking) return <div className="p-8 text-sm text-slate-500">加载中…</div>;
  if (!user) return <Login onLogin={setUser} initialError={error} />;

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-6xl items-center gap-6 px-4 py-3">
          <span className="text-lg font-semibold text-indigo-700">DevOrchestra</span>
          <nav className="flex gap-1">
            {NAV.map((item) => (
              <button
                key={item.key}
                onClick={() => setPage(item.key)}
                className={`rounded-md px-3 py-1.5 text-sm ${
                  page === item.key ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm text-slate-600">
            <span>{user.username}</span>
            <button className="btn" onClick={logout}>
              退出
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        {page === "projects" && <Projects />}
        {page === "roles" && <Roles />}
        {page === "workflows" && (
          <Workflows
            onRun={(workflowId) => {
              setRunTarget(workflowId);
              setPage("run");
            }}
          />
        )}
        {page === "run" && <RunPage key={runTarget ?? "none"} initialWorkflowId={runTarget} />}
        {page === "knowledge" && <Knowledge />}
        {page === "settings" && <Settings user={user} />}
      </main>
    </div>
  );
}

export function ErrorLine({ error }: { error: unknown }) {
  if (!error) return null;
  return <p className="mt-3 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{errorText(error)}</p>;
}
