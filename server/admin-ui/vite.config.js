import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Built assets are served by FastAPI at /admin (see server/app/main.py).
// `npm run build` writes straight into the server's static dir.
export default defineConfig({
  plugins: [react()],
  base: "/admin/",
  build: {
    outDir: "../app/static/admin",
    emptyOutDir: true,
  },
  server: {
    // Dev convenience: proxy API calls to a locally running server.
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
});
