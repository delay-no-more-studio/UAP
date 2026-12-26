import { beforeEach, expect, it, vi } from "vitest";
import { invoke } from "@tauri-apps/api/core";
import { inspectAssets } from "./core/assets";
import { createSimObjectOverrideDraft } from "./core/patch";
import type { AssetReport, PatchDraft } from "./core/types";
import { replaceJetway, type JetwayTarget } from "./replaceJetway";

vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("./core/assets", () => ({ inspectAssets: vi.fn() }));
vi.mock("./core/patch", () => ({ createSimObjectOverrideDraft: vi.fn() }));

const target: JetwayTarget = {
  path: "C:/MSFS/Community/example/SimObjects/Misc/Bridge",
  label: "Example Airport",
  folder: "Bridge",
  category: "Misc",
  package: "example",
  icao: "ZGSZ",
  origin: "Community",
};
const input = {
  source: "C:/Models/bridge.blend",
  target,
  icao: "ZGSZ",
  executable: "C:/Blender/blender.exe",
  sdk: "C:/SDK",
  community: "C:/MSFS/Community2024",
  useSteam: true,
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(inspectAssets).mockResolvedValue({ ready: true } as AssetReport);
  vi.mocked(createSimObjectOverrideDraft).mockResolvedValue({
    packageName: "zz-uap-zgsz-replacement",
    files: [{ path: "UAP.xml", bytes: new TextEncoder().encode("<Project/>") }],
  } as PatchDraft);
});

it("builds and installs the validated package after one replacement request", async () => {
  vi.mocked(invoke)
    .mockResolvedValueOnce([{ path: "sim.cfg", data: "YQ==" }])
    .mockResolvedValueOnce("C:/Jobs/entry")
    .mockResolvedValueOnce({
      files: [{ path: "sim.cfg", data: "Yg==" }],
      blendPath: "converted.blend",
    })
    .mockResolvedValueOnce({ path: "project" })
    .mockResolvedValueOnce({
      package: "project/build/package",
      log: "compile.log",
    })
    .mockResolvedValueOnce({
      path: "installed",
      backup: "backup",
      restartRequired: true,
      fileCount: 85,
    });
  const progress = vi.fn();

  const result = await replaceJetway(input, progress);

  expect(result).toMatchObject({
    path: "installed",
    blendPath: "converted.blend",
    log: "compile.log",
  });
  expect(progress.mock.calls.flat()).toEqual([
    "read",
    "convert",
    "project",
    "compile",
    "install",
  ]);
  expect(invoke).toHaveBeenNthCalledWith(3, "convert_blend", {
    source: input.source,
    targetSimObject: target.path,
    executable: input.executable,
    sdk: input.sdk,
    destination: "C:/Jobs/entry",
  });
  expect(invoke).toHaveBeenLastCalledWith("install_package", {
    package: "project/build/package",
    community: input.community,
    project: "project",
  });
});

it("leaves the current airport installation in place when SDK compilation fails", async () => {
  vi.mocked(invoke)
    .mockResolvedValueOnce([])
    .mockResolvedValueOnce("C:/Jobs/entry")
    .mockResolvedValueOnce({ files: [], blendPath: "converted.blend" })
    .mockResolvedValueOnce({ path: "project" })
    .mockRejectedValueOnce(new Error("SDK compile failed"));

  await expect(replaceJetway(input, vi.fn())).rejects.toThrow(
    "SDK compile failed",
  );
  expect(invoke).not.toHaveBeenCalledWith("install_package", expect.anything());
});

it("returns a preview when a Blender model has no MSFS jetway rig", async () => {
  const preview = {
    kind: "preview",
    ready: false,
    previewPath: "model/jetway.glb",
  } as AssetReport;
  vi.mocked(inspectAssets)
    .mockResolvedValueOnce({ ready: true } as AssetReport)
    .mockResolvedValueOnce(preview);
  vi.mocked(invoke)
    .mockResolvedValueOnce([])
    .mockResolvedValueOnce("C:/Jobs/entry")
    .mockResolvedValueOnce({ files: [], blendPath: "converted.blend" });

  await expect(replaceJetway(input, vi.fn())).resolves.toMatchObject({
    preview,
  });
  expect(createSimObjectOverrideDraft).not.toHaveBeenCalled();
  expect(invoke).not.toHaveBeenCalledWith("install_package", expect.anything());
});
