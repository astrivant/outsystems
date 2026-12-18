/** Proxy the built IIS storefront and its two actual API roles on one browser origin. */
import { defineConfig } from "vite";
import { loadFixture } from "./configuration.mjs";

const fixture = loadFixture();
const gateway = new URL(fixture.gatewayURL);

export default defineConfig({
  appType: "custom",
  publicDir: false,
  server: {
    host: gateway.hostname,
    port: Number(gateway.port || 80),
    strictPort: true,
    hmr: false,
    proxy: {
      // Vite evaluates these in insertion order; writes precede the read/static fallback.
      "/demo/write": { target: fixture.writeURL, changeOrigin: true },
      "/": { target: fixture.readURL, changeOrigin: true },
    },
  },
});
