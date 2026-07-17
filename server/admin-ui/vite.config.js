import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The admin panel is bundled with the backend: FastAPI serves it at
// /admin (same-origin, no CORS), so `npm run build` writes its output
// into the server's static dir right next door.
//
// Dev-only API proxy (used by `npm run dev`, not the built app, which
// calls the same origin it's served from). Override the target if your
// backend runs on a non-default port:
//   VITE_API_PROXY=http://127.0.0.1:8010  npm run dev
const API_PROXY = process.env.VITE_API_PROXY || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  base: "/admin/",
  build: {
    outDir: "../app/static/admin",
    emptyOutDir: true,
  },
  server: {
    proxy: { "/api": API_PROXY },
  },
});
