import { useRef, useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import { isTauri } from "@tauri-apps/api/core";
import { FolderOpen, FileBox, Upload, CheckCircle2, Box } from "lucide-react";
import type { AssetReport } from "../core/types";
import type { Locale, Texts } from "../i18n";
import IssueList from "./IssueList";
export default function ImportPanel({
  asset,
  busy,
  onFiles,
  t,
  locale,
  onConvertBlend,
  conversion,
}: {
  asset: AssetReport | null;
  busy: boolean;
  onFiles: (files: File[]) => void;
  t: Texts;
  locale: Locale;
  onConvertBlend: () => void;
  conversion: { sourcePath: string; directory: string; blendPath: string } | null;
}) {
  const [baseline, setBaseline] = useState(() => localStorage.getItem("uap-model-source-default") || "");
  const pinBaseline = async () => {
    const path = await open({multiple:false, filters:[{name:"Blender",extensions:["blend"]}], defaultPath:conversion?.sourcePath || baseline || undefined, title:locale === "en" ? "Select default bridge source" : "选择并固定默认廊桥源文件"});
    if (!path || Array.isArray(path)) return;
    localStorage.setItem("uap-model-source-default",path);
    setBaseline(path);
  };
  const folder = useRef<HTMLInputElement>(null),
    blend = useRef<HTMLInputElement>(null),
    preview = useRef<HTMLInputElement>(null);
  const changed = (input: HTMLInputElement) => {
    if (input.files?.length) onFiles(Array.from(input.files));
    input.value = "";
  };
  return (
    <section className="panel import-panel">
      <div className="panel-heading">
        <span className="section-number">01</span>
        <div>
          <h2>{t.assetTitle}</h2>
          <p>{t.assetDesc}</p>
        </div>
      </div>
      <input
        ref={folder}
        type="file"
        multiple
        {...{ webkitdirectory: "", directory: "" }}
        hidden
        onChange={(e) => changed(e.currentTarget)}
      />
      <input
        ref={blend}
        type="file"
        accept=".blend"
        hidden
        onChange={(e) => changed(e.currentTarget)}
      />
      <input
        ref={preview}
        type="file"
        accept=".glb,.gltf,.bin,.png,.jpg,.jpeg,.xml,.cfg,.dds,.ktx2"
        multiple
        hidden
        onChange={(e) => changed(e.currentTarget)}
      />
      <div className="dropzone">
        <div className="file-icon">
          <FolderOpen size={30} strokeWidth={1.4} />
        </div>
        <button
          className="primary"
          disabled={busy}
          onClick={() => folder.current?.click()}
        >
          <Upload size={16} />
          {busy ? t.loading : t.chooseFolder}
        </button>
        <p>{t.folderHint}</p>
      </div>
      <div className="import-alternatives">
        <p>{locale === "en"
          ? "Automatic wheel grounding: conversion checks each identified tire against the ground plane, levels the rigid carriage and adjusts lift columns. Unknown models need wheel/rig mapping; this does not certify animated terrain contact."
          : "轮组自动贴地：转换时逐个检查已识别轮胎的接地点，校平刚性底盘并调整升降柱。未知模型需要轮组与运动结构映射；转换检查不代表游戏动作中的地形贴合已验证。"}</p>
        <button
          className="secondary"
          disabled={busy}
          onClick={() =>
            isTauri() ? onConvertBlend() : blend.current?.click()
          }
        >
          <FileBox size={16} />
          {isTauri() ? t.convertBlend : t.chooseBlend}
        </button>
        <button
          className="text-button"
          disabled={busy}
          onClick={() => preview.current?.click()}
        >
          {t.gltfImport}
        </button>
      </div>
      <p className="help-text">
        {isTauri() ? t.convertBlendHint : t.blendHint}
      </p>
      {conversion && (
        <div className="asset-summary">
          <strong>{t.convertDone}</strong>
          <p>{t.convertWarning}</p>
          <p style={{overflowWrap:"anywhere"}}>{locale === "en" ? "Original source: " : "实际导入的原始源文件："}{conversion.sourcePath}</p>
          <p>
            {t.convertFolder}:{" "}
            <code style={{ overflowWrap: "anywhere" }}>
              {conversion.directory}
            </code>
          </p>
          <p>
            Blender:{" "}
            <code style={{ overflowWrap: "anywhere" }}>
              {conversion.blendPath}
            </code>
          </p>
        </div>
      )}
      {isTauri() && <div className="asset-summary"><button className="secondary" disabled={busy} onClick={() => void pinBaseline()}>{locale === "en" ? "Set default bridge source" : "固定默认廊桥源文件"}</button>{baseline && <p style={{overflowWrap:"anywhere"}}>{locale === "en" ? "Default source: " : "已固定默认源文件："}{baseline}</p>}<p>{locale === "en" ? "Future imports start at this source. Selecting a default does not replace the currently loaded model." : "后续导入默认定位此文件。设置默认路径不会替换当前已导入模型。"}</p></div>}
      {asset && (
        <div className="asset-summary">
          <div className="summary-title">
            {asset.ready ? (
              <CheckCircle2 size={18} className="success-text" />
            ) : (
              <Box size={18} />
            )}
            <strong>{asset.name}</strong>
            <span className="tag">
              {asset.kind === "unknown" ? t.unknown : asset.kind}
            </span>
          </div>
          <div className="file-meta">
            {asset.files.length} {t.fileCount} ·{" "}
            {asset.ready
              ? t.assetReady
              : asset.kind === "preview"
                ? t.assetPreview
                : t.assetBlocked}
          </div>
          {asset.title && (
            <div className="reference">
              <span>{t.reference}</span>
              <code>{asset.title}</code>
            </div>
          )}
          <IssueList issues={asset.issues} locale={locale} />
        </div>
      )}
    </section>
  );
}
