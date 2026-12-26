import { useRef } from "react";
import { MapPin, FileCode2, CheckCircle2, FolderOpen } from "lucide-react";
import {
  SIMOBJECT_CATEGORIES,
  type AirportReport,
  type AssetReport,
  type SimObjectCategory,
} from "../core/types";
import type { Locale, Texts } from "../i18n";
import IssueList from "./IssueList";

export type SourceMode = "airport-xml" | "simobject-override";

export default function AirportPanel({
  icao,
  setIcao,
  report,
  fileName,
  onFile,
  mode,
  setMode,
  target,
  onTargetFiles,
  targetFolder,
  setTargetFolder,
  category,
  setCategory,
  busy,
  t,
  locale,
}: {
  icao: string;
  setIcao: (s: string) => void;
  report: AirportReport | null;
  fileName: string;
  onFile: (f: File) => void;
  mode: SourceMode;
  setMode: (mode: SourceMode) => void;
  target: AssetReport | null;
  onTargetFiles: (files: File[]) => void;
  targetFolder: string;
  setTargetFolder: (folder: string) => void;
  category: SimObjectCategory;
  setCategory: (category: SimObjectCategory) => void;
  busy: boolean;
  t: Texts;
  locale: Locale;
}) {
  const input = useRef<HTMLInputElement>(null);
  const targetInput = useRef<HTMLInputElement>(null);
  return (
    <section className="panel airport-panel">
      <div className="panel-heading">
        <span className="section-number">02</span>
        <div>
          <h2>{t.airportTitle}</h2>
          <p>{t.airportDesc}</p>
        </div>
      </div>
      <div
        className="airport-source-modes"
        role="group"
        aria-label={t.sourceMode}
      >
        <button
          className={mode === "airport-xml" ? "primary" : "secondary"}
          disabled={busy}
          onClick={() => setMode("airport-xml")}
        >
          {t.airportXmlMode}
        </button>
        <button
          className={mode === "simobject-override" ? "primary" : "secondary"}
          disabled={busy}
          onClick={() => setMode("simobject-override")}
        >
          {t.simObjectMode}
        </button>
      </div>
      <div className="airport-inputs">
        <label className="field icao-field">
          <span>{t.icao}</span>
          <div className="input-with-icon">
            <MapPin size={17} />
            <input
              value={icao}
              onChange={(e) =>
                setIcao(
                  e.target.value
                    .toUpperCase()
                    .replace(/[^A-Z0-9]/g, "")
                    .slice(0, 8),
                )
              }
              maxLength={8}
              autoComplete="off"
              spellCheck={false}
            />
          </div>
        </label>
        {mode === "airport-xml" ? (
          <div className="field source-field">
            <span>{t.source}</span>
            <input
              ref={input}
              type="file"
              accept=".xml"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) onFile(f);
                e.target.value = "";
              }}
            />
            <button
              className="secondary file-choice"
              disabled={busy || icao.length < 3}
              onClick={() => input.current?.click()}
            >
              <FileCode2 size={18} />
              <span>{fileName || t.chooseXml}</span>
            </button>
          </div>
        ) : (
          <>
            <div className="field source-field">
              <span>{t.targetSimObject}</span>
              <input
                ref={targetInput}
                type="file"
                multiple
                {...{ webkitdirectory: "", directory: "" }}
                hidden
                onChange={(e) => {
                  if (e.currentTarget.files?.length)
                    onTargetFiles(Array.from(e.currentTarget.files));
                  e.currentTarget.value = "";
                }}
              />
              <button
                className="secondary file-choice"
                disabled={busy || icao.length < 3}
                onClick={() => targetInput.current?.click()}
              >
                <FolderOpen size={18} />
                <span>{target?.name || t.chooseTargetSimObject}</span>
              </button>
            </div>
          </>
        )}
      </div>
      {mode === "airport-xml" ? (
        <>
          <p className="help-text">{t.sourceHint}</p>
          {!report && (
            <div className="source-empty">
              <MapPin size={24} />
              <strong>{t.noAirport}</strong>
              <span>{icao === "ZGSZ" ? t.zgsz : t.sourceHint}</span>
            </div>
          )}
          {report && (
            <>
              <div className="airport-result">
                <div>
                  <strong>{report.icao}</strong>
                  <span>{report.name}</span>
                </div>
                <span className={`tag ${report.ready ? "success-tag" : ""}`}>
                  {report.ready && <CheckCircle2 size={13} />}
                  {report.jetways.length} {t.records}
                </span>
              </div>
              <IssueList issues={report.issues} locale={locale} />
              {report.jetways.length > 0 && (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>{t.gate}</th>
                        <th>{t.position}</th>
                        <th>{t.heading}</th>
                        <th>{t.model}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.jetways.map((p) => (
                        <tr key={p.id}>
                          <td>
                            <strong>{p.gate}</strong>
                          </td>
                          <td>
                            <code>
                              {p.latitude}, {p.longitude}
                            </code>
                            <small>
                              {p.altitude} · AGL: {p.altitudeIsAgl}
                            </small>
                          </td>
                          <td>{p.heading}°</td>
                          <td className="model-ref">{p.model}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <div className="hash-line">
                SHA-256 <code>{report.sourceHash}</code>
              </div>
            </>
          )}
        </>
      ) : (
        <>
          <p className="help-text">{t.simObjectModeHint}</p>
          <div className="airport-inputs override-fields">
            <label className="field">
              <span>{t.simObjectFolder}</span>
              <input
                value={targetFolder}
                onChange={(e) => setTargetFolder(e.target.value)}
                autoComplete="off"
                spellCheck={false}
              />
            </label>
            <label className="field">
              <span>{t.simObjectCategory}</span>
              <select
                value={category}
                onChange={(e) =>
                  setCategory(e.target.value as SimObjectCategory)
                }
              >
                {SIMOBJECT_CATEGORIES.map((category) => (
                  <option key={category} value={category}>
                    {category}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {!target ? (
            <div className="source-empty">
              <FolderOpen size={24} />
              <strong>{t.noTargetSimObject}</strong>
              <span>{t.chooseTargetSimObjectHint}</span>
            </div>
          ) : (
            <div className="airport-result">
              <div>
                <strong>{target.title || t.unknown}</strong>
                <span>
                  {target.files.length} {t.fileCount}
                </span>
              </div>
              <span className={`tag ${target.ready ? "success-tag" : ""}`}>
                {target.ready && <CheckCircle2 size={13} />}
                {target.ready ? t.targetChecked : t.assetBlocked}
              </span>
            </div>
          )}
          {target && <IssueList issues={target.issues} locale={locale} />}
        </>
      )}
    </section>
  );
}
