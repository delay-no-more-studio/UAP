import { useEffect, useState } from "react";
import { Channel, invoke, isTauri } from "@tauri-apps/api/core";
import { open } from "@tauri-apps/plugin-dialog";
import type { SdkStatus } from "../native";

const sdkPreference = "uap-msfs-2024-sdk-root";
const inspect = (root?: string) =>
  invoke<SdkStatus | null>("inspect_msfs_sdk", { root: root ?? null });
const setupStages = {
  resolving: ["正在读取微软 SDK 下载目录…", "Reading Microsoft's SDK catalog…"],
  downloading: [
    "正在从微软下载完整的 SDK Core…",
    "Downloading the full SDK Core archive from Microsoft…",
  ],
  verifying: [
    "正在解压并验证安装器签名…",
    "Extracting the archive and verifying the installer signature…",
  ],
  installing: [
    "请在微软安装窗口完成安装。",
    "Complete setup in the Microsoft installer window.",
  ],
} as const;
type SetupStage = keyof typeof setupStages;

export function useSdkSettings() {
  const [status, setStatus] = useState<SdkStatus | null>(null);
  const [pending, setPending] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isTauri()) return;
    let active = true;
    inspect(localStorage.getItem(sdkPreference) ?? undefined)
      .then((result) => {
        if (active) setStatus(result);
      })
      .catch((failure: unknown) => {
        if (active) setError(String(failure));
      })
      .finally(() => {
        if (active) setPending(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function choose(title: string, invalid: string) {
    setPending(true);
    setError("");
    try {
      const root = await open({
        directory: true,
        defaultPath: status?.root,
        title,
      });
      if (typeof root !== "string") return;
      const result = await inspect(root);
      if (!result?.isMsfs2024) {
        setError(invalid);
        return;
      }
      localStorage.setItem(sdkPreference, result.root);
      setStatus(result);
    } catch (failure) {
      setError(String(failure));
    } finally {
      setPending(false);
    }
  }

  async function scan() {
    setPending(true);
    setError("");
    try {
      const result = await inspect();
      localStorage.removeItem(sdkPreference);
      setStatus(result);
    } catch (failure) {
      setError(String(failure));
    } finally {
      setPending(false);
    }
  }

  return { status, pending, error, choose, scan };
}

export default function SdkSettings({
  english,
  status,
  pending,
  error,
  choose,
  scan,
}: ReturnType<typeof useSdkSettings> & { english: boolean }) {
  const [stage, setStage] = useState<SetupStage | null>(null);
  const [setupError, setSetupError] = useState("");
  const [runtime, setRuntime] = useState<boolean | null>(null);
  const [restartRequired, setRestartRequired] = useState(false);
  const text = (zh: string, en: string) => (english ? en : zh);
  const ready = status?.packageTool && status.blenderExporter;

  useEffect(() => {
    if (!isTauri() || ready) return;
    let active = true;
    const detectRuntime = () => {
      void invoke<boolean>("sdk_installer_runtime_ready")
        .then((installed) => {
          if (active) setRuntime(installed);
        })
        .catch(() => {
          if (active) setRuntime(null);
        });
    };
    detectRuntime();
    window.addEventListener("focus", detectRuntime);
    return () => {
      active = false;
      window.removeEventListener("focus", detectRuntime);
    };
  }, [ready]);

  function openVendorLink(dependency: "dotnet" | "sdk-terms") {
    setSetupError("");
    void invoke("open_vendor_download", { dependency }).catch((failure) =>
      setSetupError(String(failure)),
    );
  }

  async function installCore() {
    setSetupError("");
    setRestartRequired(false);
    setStage("resolving");
    try {
      const progress = new Channel<SetupStage>();
      progress.onmessage = setStage;
      const restart = await invoke<boolean>("install_sdk_core", { progress });
      setRestartRequired(restart);
      await scan();
    } catch (failure) {
      setSetupError(String(failure));
    } finally {
      setStage(null);
    }
  }

  if (!isTauri()) return null;
  return (
    <section className="panel sdk-panel" aria-label="MSFS 2024 SDK">
      <h2>MSFS 2024 SDK{status?.version ? ` ${status.version}` : ""}</h2>
      {pending ? (
        <p role="status">{text("正在检查 SDK…", "Checking SDK…")}</p>
      ) : status?.isMsfs2024 ? (
        <>
          <p role="status" style={{ overflowWrap: "anywhere" }}>
            {status.root}
          </p>
          <p>
            Package Tool ·{" "}
            {status.packageTool
              ? text("可用", "Ready")
              : text("缺失", "Missing")}
            {" · Blender "}
            {text("导出插件", "exporter")} ·{" "}
            {status.blenderExporter
              ? text("可用", "Ready")
              : text("缺失", "Missing")}
          </p>
        </>
      ) : (
        <p role="status">
          {text(
            "一键替换需要 SDK Core 的 Package Tool 和 Blender 导出插件。",
            "One-click replacement requires the SDK Core Package Tool and Blender exporter.",
          )}
        </p>
      )}
      {!ready && !pending && (
        <>
          {runtime === false && (
            <p>
              {text(
                "微软 SDK 安装器需要 .NET 8 Desktop Runtime x64。",
                "Microsoft SDK setup requires the .NET 8 Desktop Runtime x64.",
              )}
            </p>
          )}
          <div className="sdk-actions">
            {runtime !== true && (
              <button
                className="secondary"
                disabled={stage !== null}
                onClick={() => openVendorLink("dotnet")}
              >
                {text(
                  "下载 .NET 8 Desktop Runtime",
                  "Download .NET 8 Desktop Runtime",
                )}
              </button>
            )}
            <button
              className="primary"
              disabled={stage !== null || runtime === false}
              onClick={() => void installCore()}
            >
              {text(
                "下载并安装微软 SDK Core",
                "Download and install Microsoft SDK Core",
              )}
            </button>
            <button
              className="text-button"
              onClick={() => openVendorLink("sdk-terms")}
            >
              {text("微软 SDK 许可条款", "Microsoft SDK license terms")}
            </button>
          </div>
        </>
      )}
      <div className="sdk-actions">
        <button
          className="secondary"
          disabled={pending || stage !== null}
          onClick={() =>
            void choose(
              text(
                "选择 MSFS 2024 SDK 根目录",
                "Select the MSFS 2024 SDK root",
              ),
              text(
                "此目录缺少 MSFS 2024 SDK 标记。请选择 SDK 安装根目录。",
                "Select the MSFS 2024 SDK installation root.",
              ),
            )
          }
        >
          {text("选择 SDK 目录", "Choose SDK folder")}
        </button>
        <button
          className="text-button"
          disabled={pending || stage !== null}
          onClick={() => {
            setSetupError("");
            void invoke<boolean>("sdk_installer_runtime_ready")
              .then(setRuntime)
              .catch(() => setRuntime(null));
            void scan();
          }}
        >
          {text("重新自动检测", "Detect again")}
        </button>
      </div>
      {stage && <p role="status">{setupStages[stage][english ? 1 : 0]}</p>}
      {restartRequired && (
        <p role="status">
          {text(
            "微软安装器要求重启 Windows。",
            "The Microsoft installer requires a Windows restart.",
          )}
        </p>
      )}
      {setupError && <p role="alert">{setupError}</p>}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
