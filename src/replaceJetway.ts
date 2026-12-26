import { invoke } from "@tauri-apps/api/core";
import { inspectAssets } from "./core/assets";
import { createSimObjectOverrideDraft } from "./core/patch";
import {
  UapError,
  type SimObjectCategory,
  type SourceFile,
} from "./core/types";
import { base64, type ExportReceipt } from "./native";

export type JetwayTarget = {
  path: string;
  folder: string;
  category: SimObjectCategory;
  package: string;
  label: string;
  icao: string | null;
  origin: string;
};

export type AirportCatalog = {
  root: string | null;
  community: string | null;
  steam: boolean;
  targets: JetwayTarget[];
  airportReferences: {
    icao: string;
    name: string;
    models: {
      title: string | null;
      placements: number;
      targetPaths: string[];
    }[];
  }[];
};

export type ReplacementPhase =
  | "read"
  | "convert"
  | "project"
  | "compile"
  | "install";
export type Installation = {
  path: string;
  backup: string;
  fileCount: number;
  restartRequired: boolean;
};

type NativeFile = { path: string; data: string };
function decodeFiles(files: NativeFile[]): SourceFile[] {
  return files.map(({ path, data }) => ({
    path,
    bytes: Uint8Array.from(atob(data), (c) => c.charCodeAt(0)),
  }));
}

export async function replaceJetway(
  options: {
    source: string;
    target: JetwayTarget;
    icao: string;
    executable: string;
    sdk: string;
    community: string;
    useSteam: boolean;
  },
  progress: (phase: ReplacementPhase) => void,
) {
  const { source, target, icao, executable, sdk, community, useSteam } =
    options;
  progress("read");
  const original = await inspectAssets(
    decodeFiles(
      await invoke<NativeFile[]>("read_jetway_files", { path: target.path }),
    ),
  );
  if (!original.ready) {
    throw new UapError(
      "ASSET_INCOMPLETE",
      original.issues
        .map(({ code, detail }) => [code, detail].filter(Boolean).join(" · "))
        .join("\n"),
    );
  }
  const destination = await invoke<string>("create_workspace");
  progress("convert");
  const converted = await invoke<{ blendPath: string; files: NativeFile[] }>(
    "convert_blend",
    {
      source,
      targetSimObject: target.path,
      executable,
      destination,
      sdk,
    },
  );

  progress("project");
  const asset = await inspectAssets(decodeFiles(converted.files));
  if (asset.kind === "preview" && asset.previewPath) {
    return { preview: asset, blendPath: converted.blendPath };
  }
  if (!asset.ready) {
    throw new UapError(
      "ASSET_INCOMPLETE",
      asset.issues
        .map(({ code, detail }) => [code, detail].filter(Boolean).join(" · "))
        .join("\n"),
    );
  }
  const draft = await createSimObjectOverrideDraft(
    asset,
    original,
    target.folder,
    target.category,
    icao,
  );
  const { path: project } = await invoke<ExportReceipt>("export_project", {
    parent: destination,
    name: draft.packageName,
    files: draft.files.map(({ path, bytes }) => ({
      path,
      data: base64(bytes),
    })),
  });

  progress("compile");
  const { package: packagePath, log } = await invoke<{
    package: string;
    log: string;
  }>("compile_project", { project, sdk, useSteam });
  progress("install");
  const installed = await invoke<Installation>("install_package", {
    package: packagePath,
    community,
    project,
  });
  return { ...installed, project, log, blendPath: converted.blendPath };
}
