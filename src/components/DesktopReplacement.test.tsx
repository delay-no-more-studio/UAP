import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { invoke } from "@tauri-apps/api/core";
import DesktopReplacement from "./DesktopReplacement";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/plugin-dialog", () => ({
  open: vi.fn(async () => "D:/custom/other.blend"),
}));
vi.mock("./SdkSettings", () => ({
  default: () => null,
  useSdkSettings: () => ({ status: null }),
}));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

it("preselects the installed T3 file and allows manual selection on file change", async () => {
  vi.mocked(invoke).mockImplementation(async (command) => {
    if (command === "bundled_t3_model") return "D:/UAP/Models/UAP-T3.blend";
    return null;
  });
  render(<DesktopReplacement onAdvanced={vi.fn()} />);
  expect(await screen.findByText("UAP-T3.blend")).toBeTruthy();
  expect(screen.queryByLabelText(/A350-900/)).toBeNull();
  fireEvent.click(screen.getByText("更换文件"));
  expect(await screen.findByText("other.blend")).toBeTruthy();
});

it("keeps the manual importer usable in a model-free install", async () => {
  vi.mocked(invoke).mockResolvedValue(null);
  render(<DesktopReplacement onAdvanced={vi.fn()} />);
  fireEvent.click(await screen.findByText("导入 .blend"));
  expect(await screen.findByText("other.blend")).toBeTruthy();
});
