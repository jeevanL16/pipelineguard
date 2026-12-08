import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { readFileSync } from "node:fs";

const proxy = { "/api": "http://127.0.0.1:8000" };
const project = readFileSync(new URL("../pyproject.toml", import.meta.url), "utf8");
const version = project.match(/^version\s*=\s*"([^"]+)"/m)?.[1];

export default defineConfig({
  plugins: [tailwindcss(), react()],
  define: { __PIPELINEGUARD_VERSION__: JSON.stringify(version) },
  server: { proxy },
  preview: { proxy },
});
