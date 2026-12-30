import { readFileSync } from "node:fs";
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    {
      // CSS and font imports are missing from Vite's JavaScript notices.
      name: "style-notices",
      apply: "build",
      generateBundle() {
        const packages = [
          "tailwindcss",
          "tw-animate-css",
          "@fontsource-variable/geist",
        ];
        const source = packages
          .map((name) => {
            const file = path.resolve(
              import.meta.dirname,
              "node_modules",
              name,
              "LICENSE",
            );
            return [name, readFileSync(file, "utf8")].join("\n\n");
          })
          .join("\n\n");
        this.emitFile({
          type: "asset",
          fileName: "notices/styles.txt",
          source,
        });
      },
    },
  ],
  build: { license: { fileName: "notices/dependencies.txt" } },
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
    },
  },
  server: {
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      "/health": "http://localhost:8000",
    },
  },
});
