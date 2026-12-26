import { isTauri, invoke } from "@tauri-apps/api/core";
import { open } from "@tauri-apps/plugin-dialog";
import { zip } from "fflate";
import { UapError, type PatchDraft, type SourceFile } from "./core/types";
export type BlendConversion = {
  sourcePath: string;
  directory: string;
  blendPath: string;
  files: SourceFile[];
};
export type SdkStatus = {
  root: string;
  version: string | null;
  isMsfs2024: boolean;
  packageTool: boolean;
  blenderExporter: boolean;
};
export async function convertBlenderSource(sdk?: string): Promise<BlendConversion | null> {
  if (!isTauri()) throw new UapError("BLENDER_DESKTOP_REQUIRED");
  let defaultPath: string | undefined;
  try { defaultPath = localStorage.getItem("uap-model-source-default") || undefined; } catch { /* private storage can be disabled */ }
  const source = await open({
    multiple: false,
    filters: [{ name: "Blender", extensions: ["blend"] }],
    defaultPath,
  });
  if (!source || Array.isArray(source)) return null;
  const targetSimObject = await open({
    directory: true,
    multiple: false,
    title: "选择机场廊桥 SimObject 文件夹（包含 sim.cfg）",
  });
  if (!targetSimObject || Array.isArray(targetSimObject)) return null;
  let executable = await invoke<string | null>("find_blender");
  if (!executable) {
    const selected = await open({
      multiple: false,
      title: "Select Blender executable",
      filters: [{ name: "Blender", extensions: ["exe"] }],
    });
    if (!selected || Array.isArray(selected)) return null;
    executable = selected;
  }
  const destination = await open({
    directory: true,
    multiple: false,
    title: "选择转换输出目录 / Conversion output folder",
  });
  if (!destination || Array.isArray(destination)) return null;
  try {
    const result = await invoke<{
      directory: string;
      blendPath: string;
      files: { path: string; data: string }[];
    }>("convert_blend", {
      source,
      targetSimObject,
      executable,
      destination,
      ...(sdk ? { sdk } : {}),
    });
    return {
      ...result,
      sourcePath: source,
      files: result.files.map((file) => ({
        path: file.path,
        bytes: Uint8Array.from(atob(file.data), (c) => c.charCodeAt(0)),
      })),
    };
  } catch (error) {
    throw new UapError("BLENDER_CONVERSION_FAILED", String(error));
  }
}
export type ExportReceipt = { path: string; token: string };
export function base64(bytes: Uint8Array) {
  let text = "";
  const chunk = 32768;
  for (let i = 0; i < bytes.length; i += chunk)
    text += String.fromCharCode(...bytes.subarray(i, i + chunk));
  return btoa(text);
}
export async function exportDraft(
  draft: PatchDraft,
): Promise<ExportReceipt | "download" | null> {
  if (isTauri()) {
    const parent = await open({ directory: true, multiple: false });
    if (!parent || Array.isArray(parent)) return null;
    return invoke<ExportReceipt>("export_project", {
      parent,
      name: draft.packageName,
      files: draft.files.map((f) => ({ path: f.path, data: base64(f.bytes) })),
    });
  }
  const files = Object.fromEntries(draft.files.map((f) => [f.path, f.bytes]));
  const archive = await new Promise<Uint8Array>((resolve, reject) =>
    zip(files, { level: 6 }, (err, data) =>
      err ? reject(err) : resolve(data),
    ),
  );
  const url = URL.createObjectURL(
    new Blob([new Uint8Array(archive)], { type: "application/zip" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = `${draft.packageName}.zip`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  return "download";
}
export async function undoExport(token: string) {
  return invoke("undo_export", { token });
}
