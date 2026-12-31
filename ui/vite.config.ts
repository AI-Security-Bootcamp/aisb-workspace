import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// `npm run dev` serves the interface from Vite and passes the WebSocket and
// lab files on to a running Workspace (see AGENTS.md, "Developing").
const backendPort = process.env.AISB_WORKSPACE_PORT ?? "8765";
const backend = `http://localhost:${backendPort}`;

export default defineConfig({
  plugins: [react()],
  // Relative asset URLs, so the interface also works behind a path-rewriting proxy.
  base: "./",
  // Some of JupyterLab's dependencies (MathJax among them) expect names that
  // Node and webpack provide; give them what webpack would.
  define: { global: "globalThis", __dirname: JSON.stringify("/") },
  resolve: {
    // Jupyter's stylesheets refer to packages the webpack way: `~package/file.css`.
    alias: [{ find: /^~(.+)/, replacement: "$1" }],
  },
  build: {
    // The Python package serves the built interface from here.
    outDir: "../src/aisb_workspace/server/static",
    emptyOutDir: true,
    // JupyterLab's renderers and MathJax are large; they load only when an output needs them.
    chunkSizeWarningLimit: 1000,
    // A JupyterLab module calls `eval("require")` on a path that only Node takes.
    rolldownOptions: { checks: { eval: false } },
  },
  server: {
    proxy: {
      "/ws": {
        target: backend,
        ws: true,
        changeOrigin: true,
        // The server only accepts sockets opened by its own pages, so a socket from this dev
        // server's page is passed on as if from Workspace's. Only that page's: a socket any
        // other site opens to this port keeps its own Origin, and Workspace refuses it.
        configure: (proxy) =>
          proxy.on("proxyReqWs", (request, incoming) => {
            if (incoming.headers.origin === `http://${incoming.headers.host}`) request.setHeader("origin", backend);
          }),
      },
      "/files": { target: backend, changeOrigin: true },
    },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
