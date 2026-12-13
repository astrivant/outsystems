import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

// Keep frontend inputs together while preserving the shared container/CI artifact location.
export default defineConfig({
  root: fileURLToPath(new URL(".", import.meta.url)),
  publicDir: fileURLToPath(new URL("../../public", import.meta.url)),
  build: {
    outDir: fileURLToPath(new URL("../../dist", import.meta.url)),
    emptyOutDir: true,
  },
});
