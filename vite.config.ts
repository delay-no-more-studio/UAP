import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  server: { port: 1420, strictPort: true, watch: { ignored: ["**/release/**", "**/src-tauri/target*/**", "**/blender_release/**"] } },
  clearScreen: false,
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
