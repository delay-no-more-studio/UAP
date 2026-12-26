import { ShieldCheck, Check, Download, ArrowRight } from "lucide-react";
import type {
  AirportReport,
  AssetReport,
  PatchDraft,
  SimObjectCategory,
} from "../core/types";
import type { SourceMode } from "./AirportPanel";
import type { Locale, Texts } from "../i18n";
import IssueList from "./IssueList";
export default function ReviewPanel({
  airport,
  asset,
  targetAsset,
  mode,
  icao,
  targetFolder,
  category,
  draft,
  confirmed,
  setConfirmed,
  onGenerate,
  onExport,
  busy,
  exported,
  t,
  locale,
}: {
  airport: AirportReport | null;
  asset: AssetReport | null;
  targetAsset: AssetReport | null;
  mode: SourceMode;
  icao: string;
  targetFolder: string;
  category: SimObjectCategory;
  draft: PatchDraft | null;
  confirmed: boolean;
  setConfirmed: (v: boolean) => void;
  onGenerate: () => void;
  onExport: () => void;
  busy: boolean;
  exported: string;
  t: Texts;
  locale: Locale;
}) {
  const override = mode === "simobject-override";
  const validSource = override ? targetAsset?.ready : airport?.ready;
  return (
    <section className="panel review-panel">
      <div className="panel-heading">
        <span className="section-number">03</span>
        <div>
          <h2>{t.reviewTitle}</h2>
          <p>{t.reviewDesc}</p>
        </div>
      </div>
      <div className="review-target">
        <span className="airport-code">{airport?.icao ?? (icao || "—")}</span>
        <ArrowRight size={22} />
        <div>
          <strong>
            {override
              ? (targetAsset?.title ?? t.noTargetSimObject)
              : (asset?.title ?? t.noAsset)}
          </strong>
          <span>
            {override
              ? `${t.simObjectCategory}: ${category}/${targetFolder}`
              : airport
                ? `${airport.jetways.length} ${t.records}`
                : t.noAirport}
          </span>
          {override && (
            <span>
              {t.replacementAsset}: {asset?.title ?? t.noAsset}
            </span>
          )}
        </div>
      </div>
      <dl className="review-grid">
        <div>
          <dt>{t.scope}</dt>
          <dd>{override ? t.scopeOverride : t.scopeValue}</dd>
        </div>
        <div>
          <dt>{t.strategy}</dt>
          <dd>{override ? t.strategyOverride : t.strategyValue}</dd>
        </div>
        <div>
          <dt>{t.output}</dt>
          <dd>{override ? t.outputValueOverride : t.outputValue}</dd>
        </div>
        <div>
          <dt>{t.fingerprint}</dt>
          <dd className="hash">
            {(airport?.sourceHash ?? targetAsset?.fingerprint)?.slice(0, 24) ??
              "—"}
            …
          </dd>
        </div>
      </dl>
      <div className="notice">
        <ShieldCheck size={20} />
        <div>
          <strong>{t.sourceOnly}</strong>
          <p>{t.sourceOnlyDetail}</p>
        </div>
      </div>
      <label className="confirmation">
        <input
          type="checkbox"
          checked={confirmed}
          disabled={!!draft || busy}
          onChange={(e) => setConfirmed(e.target.checked)}
        />
        <span>{override ? t.acknowledgeOverride : t.acknowledge}</span>
      </label>
      {draft ? (
        <>
          <IssueList issues={draft.warnings} locale={locale} />
          <div className="draft-files">
            <div className="success-text">
              <Check size={16} />
              {t.generated}
            </div>
            <code>{draft.packageName}</code>
            <span>
              {draft.files.length} {t.fileCount}
            </span>
          </div>
          <div className="actions">
            <button className="primary" disabled={busy} onClick={onExport}>
              <Download size={16} />
              {busy ? t.exporting : t.export}
            </button>
          </div>
        </>
      ) : (
        <button
          className="primary"
          disabled={busy || !confirmed || !validSource || !asset?.ready}
          onClick={onGenerate}
        >
          {t.generate}
          <ArrowRight size={16} />
        </button>
      )}
      {exported && (
        <div className="export-result" role="status">
          <Check size={20} />
          <p>{exported}</p>
        </div>
      )}
    </section>
  );
}
