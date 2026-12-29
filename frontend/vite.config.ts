import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// 开发时把 /api 转发到后端（默认 8000 端口），避免跨域。
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": { target: "http://localhost:8000", changeOrigin: true },
    },
  },
});
