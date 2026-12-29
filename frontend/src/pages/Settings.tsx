import { useEffect, useState } from "react";
import { api, type User } from "../api";
import { ErrorLine } from "../App";

export default function Settings({ user }: { user: User }) {
  const [health, setHealth] = useState<{ status: string; database: string } | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    api.health().then(setHealth).catch(setError);
  }, []);

  return (
    <div>
      <h1 className="mb-4 text-xl font-semibold">设置</h1>
      <div className="card space-y-3 text-sm">
        <div className="grid grid-cols-3 border-b border-slate-100 pb-3">
          <div>
            <div className="text-slate-500">当前账号</div>
            <div className="font-medium">{user.username}</div>
          </div>
          <div>
            <div className="text-slate-500">服务状态</div>
            <div className="font-medium">{health?.status ?? "…"}</div>
          </div>
          <div>
            <div className="text-slate-500">数据库后端</div>
            <div className="font-medium">{health?.database ?? "…"}</div>
          </div>
        </div>
        <div className="text-slate-600">
          模型地址、密钥、数据库连接等配置通过后端环境变量（或 <code>.env</code>）设置，暂不提供在线修改：
          <ul className="mt-2 list-disc space-y-1 pl-6">
            <li>
              <code>LLM_BASE_URL</code>、<code>LLM_API_KEY</code>、<code>LLM_MODEL</code>：模型接口
            </li>
            <li>
              <code>DATABASE_URL</code>：数据库连接，默认 SQLite，可切换 PostgreSQL
            </li>
            <li>
              <code>SECRET_KEY</code>：登录令牌签名密钥，生产环境必须修改
            </li>
          </ul>
        </div>
      </div>
      <ErrorLine error={error} />
    </div>
  );
}
