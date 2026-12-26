import { beforeEach, expect, it, vi } from "vitest";
import { convertBlenderSource } from "./native";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { open } from "@tauri-apps/plugin-dialog";
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn(), isTauri: vi.fn() }));
vi.mock("@tauri-apps/plugin-dialog", () => ({ open: vi.fn() }));
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(isTauri).mockReturnValue(true);
});
it("does not run Blender when the target SimObject dialog is cancelled", async () => {
  vi.mocked(open)
    .mockResolvedValueOnce("D:/source.blend")
    .mockResolvedValueOnce(null);
  vi.mocked(invoke).mockResolvedValueOnce("D:/Blender/blender.exe");
  expect(await convertBlenderSource()).toBeNull();
  expect(invoke).not.toHaveBeenCalledWith("convert_blend", expect.anything());
});
it("imports backend bytes and returns the prepared model location", async () => {
  vi.mocked(open)
    .mockResolvedValueOnce("D:/source.blend")
    .mockResolvedValueOnce("D:/zgsz/SimObjects/Airplanes/ZGSZ-JETWAY")
    .mockResolvedValueOnce("D:/output");
  vi.mocked(invoke)
    .mockResolvedValueOnce("D:/Blender/blender.exe")
    .mockResolvedValueOnce({
      directory: "D:/output/SimObject",
      blendPath: "D:/output/prepared.blend",
      files: [{ path: "sim.cfg", data: btoa("[GENERAL]") }],
    });
  const result = await convertBlenderSource();
  expect(new TextDecoder().decode(result!.files[0].bytes)).toBe("[GENERAL]");
  expect(result!.blendPath).toBe("D:/output/prepared.blend");
  expect(invoke).toHaveBeenLastCalledWith("convert_blend", {
    source: "D:/source.blend",
    targetSimObject: "D:/zgsz/SimObjects/Airplanes/ZGSZ-JETWAY",
    destination: "D:/output",
    executable: "D:/Blender/blender.exe",
  });
});
it("reports desktop requirement in the browser without opening a picker", async () => {
  vi.mocked(isTauri).mockReturnValue(false);
  await expect(convertBlenderSource()).rejects.toMatchObject({
    code: "BLENDER_DESKTOP_REQUIRED",
  });
  expect(open).not.toHaveBeenCalled();
});
