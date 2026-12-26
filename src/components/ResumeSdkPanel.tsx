import { useState } from "react";
import { open } from "@tauri-apps/plugin-dialog";
import { isTauri } from "@tauri-apps/api/core";
import GameInstallPanel from "./GameInstallPanel";
import type { SdkStatus } from "../native";
export default function ResumeSdkPanel({
  english,
  sdk,
}: {
  english: boolean;
  sdk: SdkStatus | null;
}) {
  const [project, setProject] = useState("");
  if (!isTauri()) return null;
  const select = async () => {
    const path = await open({
      directory: true,
      title: english
        ? "Select exported UAP project"
        : "选择已导出的 UAP 工程（含 UAP.xml）",
    });
    if (path && !Array.isArray(path)) setProject(path);
  };
  return (
    <>
      <div className="panel sdk-panel">
        <button className="secondary" onClick={() => void select()}>
          {english ? "Continue an exported project" : "继续已导出的工程"}
        </button>
        <p>
          {english
            ? "Select a UAP project to continue SDK compilation and installation after restarting UAP."
            : "重新打开 UAP 后，可选择已导出的工程继续 SDK 编译与游戏安装。"}
        </p>
      </div>
      {project && (
        <GameInstallPanel
          key={project}
          project={project}
          english={english}
          sdk={sdk}
        />
      )}
    </>
  );
}
