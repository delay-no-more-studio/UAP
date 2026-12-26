import React from "react";
import ReactDOM from "react-dom/client";
import { isTauri } from "@tauri-apps/api/core";
import App from "./App";
import DesktopReplacement from "./components/DesktopReplacement";
import "./styles.css";

function Workspace() {
  const [advanced, setAdvanced] = React.useState(false);
  if (!isTauri()) return <App />;
  if (!advanced)
    return <DesktopReplacement onAdvanced={() => setAdvanced(true)} />;
  return (
    <>
      <button
        className="secondary replace-return"
        onClick={() => setAdvanced(false)}
      >
        {localStorage.getItem("uap-locale") === "en"
          ? "Back to jetway replacement"
          : "返回廊桥替换"}
      </button>
      <App />
    </>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Workspace />
  </React.StrictMode>,
);
