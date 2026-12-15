import { defineConfig } from "vite";
import { tanstackStart } from "@tanstack/react-start/plugin/vite";
import viteReact from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// GitHub Pages serves the site from https://<user>.github.io/IPGuard/
const base = process.env.BASE_PATH ?? "/IPGuard/";

export default defineConfig({
  base,
  plugins: [
    tailwindcss(),
    tanstackStart({
      router: { basepath: base },
      // Render every page to static HTML at build time: GitHub Pages has no server.
      prerender: { enabled: true, crawlLinks: true, failOnError: true },
    }),
    viteReact(),
  ],
});
