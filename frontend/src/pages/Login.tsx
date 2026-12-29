import { useState } from "react";
import { api, auth, type User } from "../api";
import { ErrorLine } from "../App";

export default function Login({ onLogin, initialError = "" }: { onLogin: (user: User) => void; initialError?: string }) {
  const [registering, setRegistering] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(initialError);
  const [busy, setBusy] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const result = registering ? await api.register(username, password) : await api.login(username, password);
      auth.token = result.access_token;
      onLogin(result.user);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-sm px-4 py-24">
      <h1 className="mb-1 text-2xl font-semibold text-indigo-700">DevOrchestra</h1>
      <p className="mb-6 text-sm text-slate-500">自定义 AI 角色与工作流编排平台</p>
      <form onSubmit={submit} className="card space-y-4">
        <div>
          <label className="label" htmlFor="username">
            用户名
          </label>
          <input
            id="username"
            className="input"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            required
          />
        </div>
        <div>
          <label className="label" htmlFor="password">
            密码
          </label>
          <input
            id="password"
            type="password"
            className="input"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
            minLength={registering ? 8 : undefined}
          />
          {registering && <p className="mt-1 text-xs text-slate-500">至少 8 位；用户名只允许字母、数字、下划线和连字符</p>}
        </div>
        <button className="btn-primary w-full" disabled={busy}>
          {registering ? "注册" : "登录"}
        </button>
        <button
          type="button"
          className="w-full text-center text-sm text-indigo-600 hover:underline"
          onClick={() => {
            setRegistering(!registering);
            setError("");
          }}
        >
          {registering ? "已有账号，去登录" : "没有账号，去注册"}
        </button>
        <ErrorLine error={error} />
      </form>
    </div>
  );
}
