import { lazy, Suspense, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowLeft,
  Check,
  Globe2,
  ShieldCheck,
  HardDrive,
  AlertTriangle,
} from "lucide-react";
import { messages, type Locale } from "./i18n";
import { inspectAssets } from "./core/assets";
import { analyzeAirport } from "./core/airport";
import { createPatchDraft, createSimObjectOverrideDraft } from "./core/patch";
import {
  UapError,
  type AirportReport,
  type AssetReport,
  type PatchDraft,
  type SimObjectCategory,
} from "./core/types";
import {
  exportDraft,
  undoExport,
  convertBlenderSource,
  type ExportReceipt,
} from "./native";
import ImportPanel from "./components/ImportPanel";
import AirportPanel from "./components/AirportPanel";
import ReviewPanel from "./components/ReviewPanel";
import ExportHistory from "./components/ExportHistory";
import GameInstallPanel from "./components/GameInstallPanel";
import ResumeSdkPanel from "./components/ResumeSdkPanel";
import SdkSettings, { useSdkSettings } from "./components/SdkSettings";
import { issueMessage } from "./components/IssueList";
import type { SourceMode } from "./components/AirportPanel";
const ModelViewer = lazy(() => import("./components/ModelViewer"));
function initialLocale(): Locale {
  try {
    return localStorage.getItem("uap-locale") === "en" ? "en" : "zh-CN";
  } catch {
    return "zh-CN";
  }
}
export default function App() {
  const sdk = useSdkSettings();
  const [locale, setLocale] = useState<Locale>(initialLocale),
    [step, setStep] = useState(0);
  const [asset, setAsset] = useState<AssetReport | null>(null),
    [airport, setAirport] = useState<AirportReport | null>(null);
  const [targetAsset, setTargetAsset] = useState<AssetReport | null>(null);
  const [targetFolder, setTargetFolder] = useState("ZGSZ-JETWAY");
  const [targetCategory, setTargetCategory] =
    useState<SimObjectCategory>("Airplanes");
  const [sourceMode, setSourceMode] = useState<SourceMode>("airport-xml");
  const [icao, setIcaoValue] = useState("ZGSZ"),
    [source, setSource] = useState<{ name: string; xml: string } | null>(null);
  const [draft, setDraft] = useState<PatchDraft | null>(null),
    [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false),
    [failure, setFailure] = useState<{ code: string; detail?: string } | null>(
      null,
    );
  const [conversion, setConversion] = useState<{
    sourcePath: string;
    directory: string;
    blendPath: string;
  } | null>(null);
  const [exported, setExported] = useState(""),
    [receipts, setReceipts] = useState<ExportReceipt[]>([]);
  const revision = useRef(0),
    t = messages[locale];
  const invalidate = () => {
    revision.current++;
    setDraft(null);
    setConfirmed(false);
    setExported("");
    setFailure(null);
    return revision.current;
  };
  const fail = (error: unknown) =>
    setFailure(
      error instanceof UapError
        ? { code: error.code, detail: error.detail }
        : {
            code: "UNKNOWN",
            detail:
              error instanceof Error
                ? error.message
                : typeof error === "string"
                  ? error
                  : JSON.stringify(error),
          },
    );
  const importFiles = async (files: File[]) => {
    setConversion(null);
    const seq = invalidate();
    setAsset(null);
    setBusy(true);
    try {
      if (
        files.length > 10_000 ||
        files.reduce((sum, f) => sum + f.size, 0) > 512 * 1024 * 1024
      )
        throw new UapError("ASSET_TOO_LARGE");
      const inputs = await Promise.all(
        files.map(async (f) => ({
          path: f.webkitRelativePath || f.name,
          bytes: new Uint8Array(await f.arrayBuffer()),
        })),
      );
      const result = await inspectAssets(inputs);
      if (seq === revision.current) setAsset(result);
    } catch (e) {
      if (seq === revision.current) fail(e);
    } finally {
      if (seq === revision.current) setBusy(false);
    }
  };
  const convertBlend = async () => {
    setBusy(true);
    setFailure(null);
    try {
      const result = await convertBlenderSource(sdk.status?.isMsfs2024 ? sdk.status.root : undefined);
      if (!result) return;
      invalidate();
      setAsset(null);
      const inspected = await inspectAssets(result.files);
      setAsset(inspected);
      setConversion({
        sourcePath: result.sourcePath,
        directory: result.directory,
        blendPath: result.blendPath,
      });
    } catch (error) {
      fail(error);
    } finally {
      setBusy(false);
    }
  };
  const importSource = async (file: File) => {
    const seq = invalidate();
    setAirport(null);
    setSource(null);
    setBusy(true);
    try {
      if (file.size > 10 * 1024 * 1024) throw new UapError("SOURCE_TOO_LARGE");
      const xml = await file.text();
      const result = await analyzeAirport(xml, icao);
      if (seq === revision.current) {
        setSource({ name: file.name, xml });
        setAirport(result);
      }
    } catch (e) {
      if (seq === revision.current) fail(e);
    } finally {
      if (seq === revision.current) setBusy(false);
    }
  };
  const importTargetFiles = async (files: File[]) => {
    const seq = invalidate();
    setTargetAsset(null);
    setBusy(true);
    try {
      if (
        files.length > 10_000 ||
        files.reduce((sum, f) => sum + f.size, 0) > 512 * 1024 * 1024
      )
        throw new UapError("ASSET_TOO_LARGE");
      const inputs = await Promise.all(
        files.map(async (file) => ({
          path: file.webkitRelativePath || file.name,
          bytes: new Uint8Array(await file.arrayBuffer()),
        })),
      );
      const folder = (files[0]?.webkitRelativePath || "")
        .replaceAll("\\", "/")
        .split("/")[0];
      const result = await inspectAssets(inputs);
      if (seq === revision.current) {
        setTargetAsset(result);
        if (folder) setTargetFolder(folder);
      }
    } catch (error) {
      if (seq === revision.current) fail(error);
    } finally {
      if (seq === revision.current) setBusy(false);
    }
  };
  const changeSourceMode = (mode: SourceMode) => {
    invalidate();
    setSourceMode(mode);
  };
  const changeIcao = (value: string) => {
    invalidate();
    setIcaoValue(value);
    setAirport(null);
    setTargetAsset(null);
    setSource(null);
    setBusy(false);
  };
  const generate = async () => {
    if (!asset || !confirmed) return;
    if (sourceMode === "airport-xml" ? !airport : !targetAsset || !targetFolder)
      return;
    const seq = revision.current;
    setBusy(true);
    setFailure(null);
    try {
      const result =
        sourceMode === "airport-xml"
          ? await createPatchDraft(airport!, asset)
          : await createSimObjectOverrideDraft(
              asset,
              targetAsset!,
              targetFolder,
              targetCategory,
              icao,
            );
      if (seq === revision.current) setDraft(result);
    } catch (e) {
      if (seq === revision.current) fail(e);
    } finally {
      if (seq === revision.current) setBusy(false);
    }
  };
  const exportProject = async () => {
    if (!draft) return;
    setBusy(true);
    setFailure(null);
    try {
      const result = await exportDraft(draft);
      if (result === "download") setExported(t.zipDownloaded);
      else if (result) {
        setReceipts((previous) => [...previous, result]);
        setExported(`${t.nativeExported}\n${result.path}`);
      }
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };
  const undo = async (receipt: ExportReceipt) => {
    setBusy(true);
    setFailure(null);
    try {
      await undoExport(receipt.token);
      setReceipts((previous) =>
        previous.filter((item) => item.token !== receipt.token),
      );
      setExported(t.undone);
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  };
  const switchLocale = () => {
    const next = locale === "zh-CN" ? "en" : "zh-CN";
    setLocale(next);
    document.documentElement.lang = next;
    try {
      localStorage.setItem("uap-locale", next);
    } catch {
      /* preference remains available for this session */
    }
  };
  return (
    <div className="app-shell">
      <header className="topbar">
        <a
          className="brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            if (!busy) setStep(0);
          }}
          aria-label="UAP"
        >
          <span className="wordmark">
            UAP<span className="brand-lines">▰</span>
          </span>
          <span className="brand-divider" />
          <span className="brand-description">
            UNIVERSAL AEROBRIDGE
            <br />
            PROJECTOR
          </span>
        </a>
        <div className="topbar-right">
          <span className="version-tag">{t.core}</span>
          <button className="locale-button" onClick={switchLocale}>
            <Globe2 size={15} />
            {locale === "zh-CN" ? "EN" : "中文"}
          </button>
        </div>
      </header>
      <main>
        <div className="page-heading">
          <div>
            <div className="eyebrow">MSFS 2024 / JETWAY WORKSPACE</div>
            <h1>{t.title}</h1>
            <p>{t.intro}</p>
          </div>
          <div className="privacy">
            <span>
              <HardDrive size={14} />
              {t.offline}
            </span>
            <span>
              <ShieldCheck size={14} />
              {t.original}
            </span>
          </div>
        </div>
        <nav className="steps" aria-label={t.app}>
          {[t.step1, t.step2, t.step3].map((label, i) => (
            <button
              key={i}
              aria-current={step === i ? "step" : undefined}
              className={step === i ? "active" : ""}
              disabled={
                busy ||
                (i === 1 && !asset) ||
                (i === 2 &&
                  (!asset?.ready ||
                    (sourceMode === "airport-xml"
                      ? !airport?.ready
                      : !targetAsset?.ready)))
              }
              onClick={() => setStep(i)}
            >
              <span className={`step-dot ${i < step ? "complete" : ""}`}>
                {i < step ? <Check size={13} /> : `0${i + 1}`}
              </span>
              {label}
              {i < 2 && <span className="step-line" />}
            </button>
          ))}
        </nav>
        {failure && (
          <div className="error-banner" role="alert">
            <AlertTriangle size={19} />
            <div>
              <strong>{issueMessage(failure.code, locale)}</strong>
              <details>
                <summary>{t.details}</summary>
                <code>
                  {failure.code}
                  {failure.detail ? `: ${failure.detail}` : ""}
                </code>
              </details>
            </div>
          </div>
        )}
        <div className={`workspace ${step === 2 ? "review-workspace" : ""}`}>
          <div className="workflow-panel">
            {step === 0 ? (
              <ImportPanel
                asset={asset}
                busy={busy}
                onFiles={(files) => void importFiles(files)}
                onConvertBlend={() => void convertBlend()}
                conversion={conversion}
                t={t}
                locale={locale}
              />
            ) : step === 1 ? (
              <AirportPanel
                icao={icao}
                setIcao={changeIcao}
                report={airport}
                fileName={source?.name ?? ""}
                onFile={(f) => void importSource(f)}
                mode={sourceMode}
                setMode={changeSourceMode}
                target={targetAsset}
                onTargetFiles={(files) => void importTargetFiles(files)}
                targetFolder={targetFolder}
                setTargetFolder={(folder) => {
                  invalidate();
                  setTargetFolder(folder);
                }}
                category={targetCategory}
                setCategory={(category) => {
                  invalidate();
                  setTargetCategory(category);
                }}
                busy={busy}
                t={t}
                locale={locale}
              />
            ) : (
              <ReviewPanel
                airport={airport}
                asset={asset}
                targetAsset={targetAsset}
                mode={sourceMode}
                icao={icao}
                targetFolder={targetFolder}
                category={targetCategory}
                draft={draft}
                confirmed={confirmed}
                setConfirmed={setConfirmed}
                onGenerate={() => void generate()}
                onExport={() => void exportProject()}
                busy={busy}
                exported={exported}
                t={t}
                locale={locale}
              />
            )}
            {step === 2 && exported && receipts.at(-1) && (
              <>
                <SdkSettings english={locale === "en"} {...sdk} />
                <GameInstallPanel key={receipts.at(-1)!.path} project={receipts.at(-1)!.path} english={locale === "en"} sdk={sdk.status} />
              </>
            )}
          </div>
          <div className="preview-column">
            {step === 0 && (
              <>
                <SdkSettings english={locale === "en"} {...sdk} />
                <ResumeSdkPanel english={locale === "en"} sdk={sdk.status} />
              </>
            )}
            <Suspense
              fallback={
                <div className="panel preview-loading">{t.previewBusy}</div>
              }
            >
              <ModelViewer asset={asset} t={t} />
            </Suspense>
            <div className="pipeline">
              <span className="current">
                <span>1</span>
                {t.stageSource}
              </span>
              <ArrowRight size={13} />
              <span>
                <span>2</span>
                {t.stageCompile}
              </span>
              <ArrowRight size={13} />
              <span>
                <span>3</span>
                {t.stageGame}
              </span>
            </div>
          </div>
        </div>
        <ExportHistory
          receipts={receipts}
          onUndo={(receipt) => void undo(receipt)}
          busy={busy}
          locale={locale}
        />
        <div className="navigation-actions">
          {step > 0 && (
            <button
              className="secondary"
              disabled={busy}
              onClick={() => setStep(step - 1)}
            >
              <ArrowLeft size={16} />
              {t.back}
            </button>
          )}
          <span />
          {step < 2 && (
            <button
              className="primary"
              disabled={
                busy ||
                (step === 0
                  ? !asset
                  : !asset?.ready ||
                    (sourceMode === "airport-xml"
                      ? !airport?.ready
                      : !targetAsset?.ready))
              }
              onClick={() => setStep(step + 1)}
            >
              {t.next}
              <ArrowRight size={16} />
            </button>
          )}
        </div>
      </main>
      <footer>
        <span>{t.footer}</span>
        <span>MSFS 2024 · {t.stageSource}</span>
      </footer>
    </div>
  );
}
