import { Undo2 } from "lucide-react";
import type { ExportReceipt } from "../native";
import type { Locale } from "../i18n";
export default function ExportHistory({
  receipts,
  onUndo,
  busy,
  locale,
}: {
  receipts: ExportReceipt[];
  onUndo: (receipt: ExportReceipt) => void;
  busy: boolean;
  locale: Locale;
}) {
  if (!receipts.length) return null;
  const en = locale === "en";
  return (
    <section
      className="panel export-history"
      aria-label={en ? "Source exports this session" : "本次会话导出的源工程"}
    >
      <h2>{en ? "Source exports this session" : "本次会话导出的源工程"}</h2>
      <p>
        {en
          ? "Undo removes only the selected exported source folder. It does not restore or change MSFS. Available for this app session."
          : "撤销仅移除选中的已导出源工程目录，不会恢复或更改 MSFS。记录在本次应用会话内可用。"}
      </p>
      <ul>
        {receipts.map((receipt) => (
          <li key={receipt.token}>
            <code>{receipt.path}</code>{" "}
            <button
              className="secondary"
              disabled={busy}
              onClick={() => onUndo(receipt)}
              aria-label={`${en ? "Undo source export" : "撤销源工程导出"}: ${receipt.path}`}
            >
              <Undo2 size={16} />
              {en ? "Undo source export" : "撤销源工程导出"}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
