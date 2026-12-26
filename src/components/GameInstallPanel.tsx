import { useState } from "react";
import { invoke, isTauri } from "@tauri-apps/api/core";
import { open } from "@tauri-apps/plugin-dialog";
import type { SdkStatus } from "../native";
type Build = {
  project: string;
  package: string;
  log: string;
  fileCount: number;
};
type Installed = {
  path: string;
  backup: string;
  fileCount: number;
  restartRequired: boolean;
};
export default function GameInstallPanel({
  project,
  english,
  sdk,
}: {
  project: string;
  english: boolean;
  sdk: SdkStatus | null;
}) {
  const [build, setBuild] = useState<Build | null>(null);
  const [installed, setInstalled] = useState<Installed | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [useSteam, setUseSteam] = useState(false);
  const text = (zh: string, en: string) => (english ? en : zh);
  const compile = async () => {
    if (!sdk?.packageTool) return;
    setError("");
    setBusy(true);
    setBuild(null);
    setInstalled(null);
    try {
      setBuild(
        await invoke<Build>("compile_project", {
          project,
          sdk: sdk.root,
          useSteam,
        }),
      );
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };
  const install = async () => {
    if (!build) return;
    setError("");
    const community = await open({
      directory: true,
      title: text(
        "选择 MSFS 2024 Community 目录",
        "Select MSFS 2024 Community directory",
      ),
    });
    if (!community || Array.isArray(community)) return;
    setBusy(true);
    try {
      setInstalled(
        await invoke<Installed>("install_package", {
          package: build.package,
          project,
          community,
        }),
      );
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  };
  if (!isTauri()) return null;
  return (
    <section className="panel sdk-panel" aria-label="SDK and game installation">
      <h2>{text("SDK 编译与游戏安装", "SDK build and game installation")}</h2>
      <p>
        {text(
          "编译当前导出的工程，校验模型、PBR 材质和贴图依赖后安装。原机场保持不变；同目标的旧 UAP 包会移入备份。",
          "Build this exported project, validate models, PBR materials and textures, then install. Previous UAP packages for this target are backed up; original scenery is preserved.",
        )}
      </p>
      <p>
        <label>
          <input
            type="checkbox"
            checked={useSteam}
            disabled={busy}
            onChange={(event) => setUseSteam(event.target.checked)}
          />{" "}
          {text(
            "同时安装 Steam 和微软商店版时，优先使用 Steam",
            "Prefer Steam when both editions are installed",
          )}
        </label>
      </p>
      <button
        className="primary"
        disabled={busy || !sdk?.packageTool}
        onClick={() => void compile()}
      >
        {text("使用 SDK 编译", "Build with SDK")}
      </button>
      {!sdk?.packageTool && (
        <p>
          {text(
            "编译需要 MSFS 2024 SDK 的 Package Tool。",
            "Building requires the MSFS 2024 SDK Package Tool.",
          )}
        </p>
      )}
      {busy && (
        <p role="status">
          {text(
            "正在执行，请保持 UAP 打开。若 Steam 提示确认启动模拟器，请选择继续。",
            "Working; keep UAP open. If Steam asks to launch the simulator, select Continue.",
          )}
        </p>
      )}
      {build && (
        <>
          <p role="status">
            {text("编译并校验通过", "Build validated")} · {build.fileCount}{" "}
            {text("文件", "files")}
          </p>
          <p style={{ overflowWrap: "anywhere" }}>{build.package}</p>
          <p style={{ overflowWrap: "anywhere" }}>
            {text("编译日志：", "Build log: ")}
            {build.log}
          </p>
          <button
            className="primary"
            disabled={busy || !!installed}
            onClick={() => void install()}
          >
            {text("安装到游戏 Community", "Install to game Community")}
          </button>
        </>
      )}
      {installed && (
        <div role="status">
          <p>
            {text(
              "已安装；重新启动模拟器后加载 ZGSZ。",
              "Installed; restart the simulator and load ZGSZ.",
            )}
          </p>
          <p style={{ overflowWrap: "anywhere" }}>{installed.path}</p>
          <p style={{ overflowWrap: "anywhere" }}>
            {text("旧包备份：", "Previous package backup: ")}
            {installed.backup}
          </p>
          <p>
            {text(
              "安装成功不代表已完成游戏内位置、动画和 GSX 验证。",
              "Installation does not certify in-game placement, animations or GSX.",
            )}
          </p>
        </div>
      )}
      {error && (
        <p
          role="alert"
          style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}
        >
          {error}
        </p>
      )}
    </section>
  );
}
