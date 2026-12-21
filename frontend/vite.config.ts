import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Keep the stable React runtime cacheable across UI-only releases.
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          react: ["react", "react-dom/client", "react/jsx-runtime"],
        },
      },
    },
  },
  server: {
    host: true,
    port: 5173,
    allowedHosts: ["localhost"],
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
