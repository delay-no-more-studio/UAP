import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { open } from "@tauri-apps/plugin-dialog";
import {
  ArrowRight,
  CheckCircle2,
  FileBox,
  Globe2,
  LoaderCircle,
  MapPin,
  Settings2,
} from "lucide-react";
import {
  replaceJetway,
  type AirportCatalog,
  type JetwayTarget,
  type ReplacementPhase,
} from "../replaceJetway";
import SdkSettings, { useSdkSettings } from "./SdkSettings";
import { UapError, type AssetReport } from "../core/types";
import { messages } from "../i18n";

const ModelViewer = lazy(() => import("./ModelViewer"));

const phases = {
  read: ["正在读取机场廊桥", "Reading the airport jetway"],
  convert: ["正在用 Blender 转换模型", "Converting the model in Blender"],
  project: ["正在生成替换工程", "Preparing the replacement project"],
  compile: ["正在后台编译", "Building in the background"],
  install: ["正在校验并安装", "Validating and installing"],
} satisfies Record<ReplacementPhase, [string, string]>;

type Result = Exclude<
  Awaited<ReturnType<typeof replaceJetway>>,
  { preview: AssetReport }
>;
type PreparedSource = { target: string; original: string | null };
const comparablePath = (path: string) =>
  path.replaceAll("\\", "/").replace(/\/+$/, "").toLowerCase();

export default function DesktopReplacement({
  onAdvanced,
}: {
  onAdvanced: () => void;
}) {
  const [english, setEnglish] = useState(
    () => localStorage.getItem("uap-locale") === "en",
  );
  const text = (zh: string, en: string) => (english ? en : zh);
  const sdk = useSdkSettings();
  const settings = useRef<HTMLDetailsElement>(null);
  const [source, setSource] = useState("");
  const [prepared, setPrepared] = useState<PreparedSource | null>(null);
  const [executable, setExecutable] = useState<string | null>(null);
  const [catalog, setCatalog] = useState<AirportCatalog | null>(null);
  const [scanning, setScanning] = useState(true);
  const [preferSteam, setPreferSteam] = useState<boolean | null>(null);
  const [query, setQuery] = useState("");
  const [target, setTarget] = useState<JetwayTarget | null>(null);
  const [icao, setIcao] = useState("");
  const [phase, setPhase] = useState<ReplacementPhase | null>(null);
  const [failedPhase, setFailedPhase] = useState<ReplacementPhase | null>(null);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [preview, setPreview] = useState<AssetReport | null>(null);
  const [startup, setStartup] = useState(true);
  const retargeting =
    prepared &&
    target &&
    comparablePath(prepared.target) !== comparablePath(target.path);
  const replacementSource = retargeting ? (prepared.original ?? "") : source;
  const busy = phase !== null;
  const ready = Boolean(
    executable &&
      sdk.status?.packageTool &&
      sdk.status.blenderExporter &&
      catalog?.community,
  );
  const visibleTargets = [...(catalog?.targets ?? [])];
  if (target && !visibleTargets.some(({ path }) => path === target.path))
    visibleTargets.unshift(target);
  const search = query.trim().toLowerCase();
  const airportMatches = (catalog?.airportReferences ?? []).filter(
    ({ icao, name }) =>
      search &&
      [icao, name].some((value) => value.toLowerCase().includes(search)),
  );
  const matchedAirport =
    airportMatches.find(({ icao }) => icao.toLowerCase() === search) ??
    (airportMatches.length === 1 ? airportMatches[0] : undefined);
  const matchedPaths = new Set(
    (matchedAirport ? [matchedAirport] : airportMatches).flatMap(({ models }) =>
      models.flatMap(({ targetPaths }) => targetPaths),
    ),
  );
  const unresolved =
    matchedAirport?.models.filter(({ targetPaths }) => !targetPaths.length) ??
    [];
  const sharedAirports = target
    ? (catalog?.airportReferences ?? [])
        .filter(
          (airport) =>
            airport.icao !== icao &&
            airport.models.some(({ targetPaths }) =>
              targetPaths.includes(target.path),
            ),
        )
        .map(({ icao }) => icao)
    : [];
  const filtered = visibleTargets.filter(
    ({ icao, label, folder, package: packageName, path }) =>
      path === target?.path ||
      matchedPaths.has(path) ||
      [icao, label, folder, packageName].some((value) =>
        value?.toLowerCase().includes(search),
      ),
  );

  async function scan(root?: string) {
    setScanning(true);
    try {
      const updated = await invoke<AirportCatalog>("scan_airports", {
        root: root ?? null,
      });
      setCatalog(updated);
      setTarget(
        (current) =>
          updated.targets.find(({ path }) => path === current?.path) ?? null,
      );
      return updated;
    } finally {
      setScanning(false);
    }
  }

  useEffect(() => {
    let active = true;
    // Some installations ship only the editor. A slow lookup must never
    // replace a model that the user already chose in the file picker.
    void invoke<string | null>("bundled_t3_model")
      .then((model) => {
        if (active && typeof model === "string" && model)
          setSource((current) => current || model);
      })
      .catch(() => {});
    Promise.allSettled([
      invoke<string | null>("find_blender"),
      invoke<AirportCatalog>("scan_airports", {
        root: localStorage.getItem("uap-packages-root"),
      }),
    ]).then(([blender, airports]) => {
      if (!active) return;
      if (blender.status === "fulfilled")
        setExecutable(localStorage.getItem("uap-blender-exe") || blender.value);
      if (airports.status === "fulfilled") setCatalog(airports.value);
      const failure = [blender, airports].find(
        (entry) => entry.status === "rejected",
      );
      if (failure?.status === "rejected") setError(String(failure.reason));
      setStartup(false);
      setScanning(false);
    });
    return () => {
      active = false;
    };
  }, []);

  function selectTarget(entry: JetwayTarget | null) {
    setTarget(entry);
    setIcao(
      entry && matchedAirport && matchedPaths.has(entry.path)
        ? matchedAirport.icao
        : (entry?.icao ?? ""),
    );
    setResult(null);
    setError("");
    setFailedPhase(null);
  }

  async function pick(kind: "source" | "blender" | "packages" | "target") {
    try {
      const path = await open({
        directory: kind === "packages" || kind === "target",
        multiple: false,
        defaultPath:
          kind === "source"
            ? source || undefined
            : kind === "packages"
              ? (catalog?.root ?? undefined)
              : undefined,
        filters:
          kind === "source"
            ? [{ name: "Blender", extensions: ["blend"] }]
            : kind === "blender"
              ? [{ name: "Blender", extensions: ["exe"] }]
              : undefined,
      });
      if (typeof path !== "string") return;
      setError("");
      setFailedPhase(null);
      setResult(null);
      if (kind === "source") {
        setPreview(null);
        const provenance = await invoke<PreparedSource | null>(
          "inspect_prepared_source",
          { source: path, executable },
        );
        setPrepared(provenance);
        setSource(path);
      }
      if (kind === "target")
        selectTarget(await invoke<JetwayTarget>("describe_jetway", { path }));
      if (kind === "blender") {
        if (!/(^|[\\/])blender\.exe$/i.test(path))
          throw new Error(text("请选择 blender.exe", "Choose blender.exe"));
        localStorage.setItem("uap-blender-exe", path);
        setExecutable(path);
        if (source) {
          setPrepared(
            await invoke<PreparedSource | null>("inspect_prepared_source", {
              source,
              executable: path,
            }),
          );
        }
      }
      if (kind === "packages") {
        const updated = await scan(path);
        if (updated.root)
          localStorage.setItem("uap-packages-root", updated.root);
      }
    } catch (failure) {
      setError(String(failure));
    }
  }

  async function start() {
    if (
      busy ||
      !ready ||
      !replacementSource ||
      !target ||
      !executable ||
      !sdk.status ||
      !catalog?.community
    )
      return;
    setResult(null);
    setPreview(null);
    setError("");
    setFailedPhase(null);
    let current: ReplacementPhase = "read";
    try {
      const outcome = await replaceJetway(
        {
          source: replacementSource,
          target,
          icao,
          executable,
          sdk: sdk.status.root,
          community: catalog.community,
          useSteam: preferSteam ?? catalog.steam,
        },
        (next) => {
          current = next;
          setPhase(next);
        },
      );
      if (outcome.preview) setPreview(outcome.preview);
      else setResult(outcome);
    } catch (failure) {
      setFailedPhase(current);
      setError(
        failure instanceof UapError
          ? failure.detail || failure.code
          : String(failure),
      );
    } finally {
      setPhase(null);
    }
  }

  return (
    <div className="app-shell replace-shell">
      <header className="topbar">
        <div className="replace-wordmark">
          UAP <span>UNIVERSAL AEROBRIDGE PROJECTOR</span>
        </div>
        <button
          className="locale-button"
          onClick={() => {
            localStorage.setItem("uap-locale", english ? "zh-CN" : "en");
            document.documentElement.lang = english ? "zh-CN" : "en";
            setEnglish(!english);
          }}
        >
          <Globe2 size={15} /> {english ? "中文" : "EN"}
        </button>
      </header>
      <main className="replace-main">
        <h1>{text("替换机场廊桥", "Replace an airport jetway")}</h1>
        <section className="panel replace-form">
          <div className="replace-field">
            <div className="replace-icon">
              <FileBox size={20} />
            </div>
            <div>
              <h2>{text("Blender 模型", "Blender model")}</h2>
              <div className="replace-file">
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() => void pick("source")}
                >
                  {text(
                    source ? "更换文件" : "导入 .blend",
                    source ? "Change file" : "Import .blend",
                  )}
                </button>
                {source && (
                  <span title={source}>{source.split(/[\\/]/).at(-1)}</span>
                )}
              </div>
            </div>
          </div>
          <div className="replace-field">
            <div className="replace-icon">
              <MapPin size={20} />
            </div>
            <div>
              <h2>{text("目标机场", "Target airport")}</h2>
              <div className="replace-controls">
                <input
                  type="search"
                  value={query}
                  disabled={busy || scanning}
                  aria-label={text("搜索机场", "Search airports")}
                  placeholder={text(
                    "搜索 ICAO、机场或廊桥",
                    "Search by ICAO, airport or jetway",
                  )}
                  onChange={(event) => {
                    setQuery(event.target.value);
                    if (target) selectTarget(null);
                  }}
                />
                <select
                  aria-label={text("机场廊桥", "Airport jetway")}
                  disabled={busy || scanning || !filtered.length}
                  value={target?.path ?? ""}
                  onChange={(event) =>
                    selectTarget(
                      filtered.find(
                        ({ path }) => path === event.target.value,
                      ) ?? null,
                    )
                  }
                >
                  <option value="">
                    {scanning
                      ? text("正在扫描机场…", "Scanning airports…")
                      : !filtered.length && unresolved.length
                        ? text(
                            "找到机场，廊桥型号缺失",
                            "Airport found, jetway models unavailable",
                          )
                        : !filtered.length
                          ? text("没有匹配的廊桥", "No matching jetways")
                          : text("选择机场廊桥", "Select an airport jetway")}
                  </option>
                  {filtered.map((entry) => (
                    <option key={entry.path} value={entry.path}>
                      {[
                        matchedAirport && matchedPaths.has(entry.path)
                          ? matchedAirport.icao
                          : entry.icao,
                        entry.label,
                        entry.folder,
                        entry.origin,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </option>
                  ))}
                </select>
              </div>
              {target && (
                <div className="replace-scope">
                  <label>
                    ICAO{" "}
                    <input
                      value={icao}
                      disabled={busy}
                      maxLength={8}
                      onChange={(event) => {
                        setIcao(event.target.value.toUpperCase().trim());
                        setResult(null);
                      }}
                    />
                  </label>
                  <span>
                    {text(
                      "同一廊桥型号的所有机位会一起替换。",
                      "All stands using this jetway model will be replaced.",
                    )}
                    {sharedAirports.length > 0 &&
                      " " +
                        text(
                          `此型号也被 ${sharedAirports.join("、")} 引用。`,
                          `This model is also used by ${sharedAirports.join(", ")}.`,
                        )}
                  </span>
                </div>
              )}
              {!!unresolved.length && (
                <div className="replace-note" role="status">
                  <p>
                    {text(
                      `已从 ${matchedAirport?.icao} 的地景读取以下廊桥引用。本机没有对应的可用模型。`,
                      `Scenery for ${matchedAirport?.icao} references the following unavailable jetway models.`,
                    )}
                  </p>
                  <ul>
                    {unresolved.map(({ title, placements }) => (
                      <li key={title ?? "unresolved"}>
                        {title ??
                          text(
                            "未识别的模型引用",
                            "Unidentified model reference",
                          )}
                        {" · "}
                        {placements} {text("条放置记录", "placements")}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {retargeting && (
                <p className="replace-note">
                  {prepared.original
                    ? text(
                        "此文件已适配另一座机场。替换时将使用它的源 .blend 为当前廊桥重新适配。",
                        "This is a copy fitted to a different target. UAP will use its source .blend to refit it.",
                      )
                    : text(
                        "此文件已适配另一座机场，源 .blend 不在记录的位置。请导入原始模型进行适配。",
                        "This copy is fitted to a different target and its source moved. Import the original .blend to refit it.",
                      )}
                </p>
              )}
              {!scanning && !filtered.length && !unresolved.length && (
                <p className="replace-note">
                  {text(
                    "列表显示本机可读取的廊桥。可在设置中刷新机场列表，或指定廊桥目录。",
                    "The list shows readable jetways. Refresh the list or choose a jetway folder in Settings.",
                  )}
                </p>
              )}
            </div>
          </div>
          <div className="replace-actions">
            <button
              className="primary"
              disabled={
                busy ||
                !ready ||
                !replacementSource ||
                !target ||
                !/^[A-Z0-9]{3,8}$/.test(icao)
              }
              onClick={() => void start()}
            >
              {busy ? (
                <LoaderCircle size={17} className="replace-spinner" />
              ) : (
                <ArrowRight size={17} />
              )}
              {text("替换廊桥", "Replace jetway")}
            </button>
            {!ready && !startup && !sdk.pending && (
              <button
                className="text-button"
                onClick={() => {
                  if (settings.current) settings.current.open = true;
                }}
              >
                {text("完成环境设置", "Finish setup")}
              </button>
            )}
          </div>
        </section>
        {phase && (
          <div className="panel replace-feedback" role="status">
            <LoaderCircle className="replace-spinner" size={20} />
            <div>
              <strong>{phases[phase][english ? 1 : 0]}</strong>
              {phase === "compile" && (
                <p>
                  {text(
                    "若 Steam 提示确认启动，请点继续。",
                    "If Steam asks to confirm the launch, select Continue.",
                  )}
                </p>
              )}
            </div>
          </div>
        )}
        {result && (
          <div className="panel replace-feedback" role="status">
            <CheckCircle2 size={21} />
            <div>
              <strong>
                {text("廊桥已安装", "Jetway installed")} · {icao}
              </strong>
              <p>
                {text(
                  "重新启动 MSFS 2024 后即可在机位检查。",
                  "Restart MSFS 2024 to inspect the result at the gate.",
                )}
              </p>
              <details>
                <summary>
                  {text("安装路径与日志", "Installation paths and log")}
                </summary>
                <dl>
                  <dt>{text("安装包", "Installed package")}</dt>
                  <dd>{result.path}</dd>
                  <dt>{text("旧包备份", "Backup")}</dt>
                  <dd>{result.backup}</dd>
                  <dt>{text("编译日志", "Build log")}</dt>
                  <dd>{result.log}</dd>
                  <dt>{text("转换后的模型", "Converted model")}</dt>
                  <dd>{result.blendPath}</dd>
                </dl>
              </details>
            </div>
          </div>
        )}
        {preview && (
          <>
            <div className="panel replace-feedback" role="status">
              <CheckCircle2 size={21} />
              <div>
                <strong>
                  {text("Blender 模型已导入", "Blender model imported")}
                </strong>
                <p>
                  {text(
                    "此文件可预览。要安装为可由 GSX 驱动的廊桥，请提供与模型骨架对应的 MSFS 廊桥定义。",
                    "The model is ready to preview. Installing it as a GSX-operated jetway requires an MSFS jetway definition matching its rig.",
                  )}
                </p>
              </div>
            </div>
            <Suspense fallback={null}>
              <ModelViewer
                asset={preview}
                t={messages[english ? "en" : "zh-CN"]}
              />
            </Suspense>
          </>
        )}
        {error && (
          <div className="error-banner replace-error" role="alert">
            <strong>
              {failedPhase
                ? phases[failedPhase][english ? 1 : 0] +
                  text("时出错", " failed")
                : text("操作失败", "Action failed")}
            </strong>
            <div>{error}</div>
          </div>
        )}
        <details className="replace-settings" ref={settings}>
          <summary>
            <Settings2 size={16} />{" "}
            {text("设置与高级工具", "Settings and advanced tools")}
          </summary>
          <div className="replace-settings-content">
            <section className="panel sdk-panel">
              <h2>{text("本地环境", "Local environment")}</h2>
              <p>Blender · {executable ?? text("未找到", "Not found")}</p>
              <p>MSFS 2024 · {catalog?.root ?? text("未找到", "Not found")}</p>
              <label>
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={preferSteam ?? catalog?.steam ?? false}
                  onChange={(event) => setPreferSteam(event.target.checked)}
                />{" "}
                Steam
              </label>
              <div className="sdk-actions">
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() => void pick("blender")}
                >
                  {text("选择 Blender", "Choose Blender")}
                </button>
                {!executable && (
                  <button
                    className="secondary"
                    disabled={busy}
                    onClick={() => {
                      setError("");
                      void invoke("open_vendor_download", {
                        dependency: "blender",
                      }).catch((failure) => setError(String(failure)));
                    }}
                  >
                    {text("下载 Blender", "Download Blender")}
                  </button>
                )}
                {!executable && (
                  <button
                    className="text-button"
                    disabled={busy}
                    onClick={() => {
                      setError("");
                      void invoke<string | null>("find_blender")
                        .then(setExecutable)
                        .catch((failure) => setError(String(failure)));
                    }}
                  >
                    {text("重新检测 Blender", "Detect Blender again")}
                  </button>
                )}
                <button
                  className="secondary"
                  disabled={busy || scanning}
                  onClick={() => void pick("packages")}
                >
                  {text("选择游戏目录", "Choose packages folder")}
                </button>
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() => void pick("target")}
                >
                  {text("选择廊桥目录", "Choose jetway folder")}
                </button>
                <button
                  className="text-button"
                  disabled={busy || scanning}
                  onClick={() => {
                    setError("");
                    void scan(catalog?.root ?? undefined).catch((failure) =>
                      setError(String(failure)),
                    );
                  }}
                >
                  {text("刷新机场列表", "Refresh airports")}
                </button>
              </div>
            </section>
            <fieldset disabled={busy} className="replace-sdk-settings">
              <SdkSettings english={english} {...sdk} />
            </fieldset>
            <button
              className="text-button"
              disabled={busy}
              onClick={onAdvanced}
            >
              {text("打开高级工作区", "Open advanced workspace")}
            </button>
          </div>
        </details>
      </main>
    </div>
  );
}
