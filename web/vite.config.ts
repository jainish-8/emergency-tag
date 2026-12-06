import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: false,
      },
      "/t": {
        target: "http://localhost:8000",
        changeOrigin: false,
      },
      "/a": {
        target: "http://localhost:8000",
        changeOrigin: false,
      },
      "/health": {
        target: "http://localhost:8000",
        changeOrigin: false,
      },
    },
  },
});
