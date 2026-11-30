import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The API runs on :8000. Proxying /api keeps the browser on one origin (no CORS, no env vars).
export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  ...(mode === "v2" && { build: { outDir: "dist-v2", rollupOptions: { input: "editor.html" } } }),
  server: {
    port: 5173,
    ...(mode === "v2" && { cors: false, fs: { strict: true, allow: ["."] } }),
    proxy: { [mode === "v2" ? "/api/v2" : "/api"]: "http://127.0.0.1:8000" },
  },
  ...(mode === "v2" && { preview: { host: "127.0.0.1", port: 5173, strictPort: true, cors: false } }),
}));
