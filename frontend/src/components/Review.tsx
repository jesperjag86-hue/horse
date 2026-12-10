import { useState } from "react";
import { ApiError, type ApiOptions, type Value } from "../api";
import { editorName } from "../editor";
import { formatValue, formatWhen, label } from "../format";
import { correctRun, type Correction, type Run } from "../runs";

/** The values an underwriter can correct (comparisons/corrections.py, CorrectionRules). */
const FIELDS = ["policyholder", "policy_number", "currency", "old_period", "new_period", "old_premium", "new_premium"];
const LISTS = ["changes", "unclear"]; // one entry per line
const WIDE = ["policyholder", "old_period", "new_period"];

/** A change as one line, as the correction form reads it: "area | old | new | importance". */
function changeLine(c: Value): string {
  if (!c || typeof c !== "object" || Array.isArray(c)) return String(c ?? "");
  return [c.area, c.old ?? "-", c.new ?? "-", c.importance ?? "medium"].map((v) => String(v)).join(" | ");
}

function asText(field: string, value: Value | undefined): string {
  if (value === null || value === undefined) return "";
  if (field === "changes" && Array.isArray(value)) return value.map(changeLine).join("\n");
  if (Array.isArray(value)) return value.map((v) => String(v)).join("\n");
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

/** "Correct values": every value that can be corrected; Save sends what changed. */
export function CorrectionForm({
  run,
  values,
  api,
  onSaved,
}: {
  run: Run;
  values: Record<string, Value>;
  api: ApiOptions;
  onSaved: (run: Run) => void;
}) {
  const current = (): Record<string, string> =>
    Object.fromEntries([...FIELDS, ...LISTS].map((f) => [f, asText(f, values[f])]));
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<Record<string, string>>(current);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function start() {
    setDraft(current());
    setError(null);
    setOpen(true);
  }

  async function save() {
    const before = current();
    const changes = Object.entries(draft)
      .filter(([field, value]) => value.trim() !== before[field].trim())
      .map(([field, value]) => ({ field, value }));
    if (changes.length === 0) return setOpen(false);
    if (!editorName()) return setError("Type your name at the top of the page first.");
    setBusy(true);
    setError(null);
    try {
      onSaved(await correctRun(run.id, changes, editorName(), api));
      setOpen(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <button type="button" className="secondary" onClick={start}>
        Correct values
      </button>
    );
  }
  const set = (field: string) => (e: { target: { value: string } }) => setDraft({ ...draft, [field]: e.target.value });
  return (
    <section className="correction-form" aria-label="Correct values">
      <h2>Correct values</h2>
      <p className="muted small">
        Change what the pipeline got wrong. The read is kept as it was; your corrections are stored with your name.
        Premiums as plain numbers (1234.56 or 1.234,56). Changes one per line, as "area | old | new | importance"
        (old or new "-" when the item is only in the other policy; importance high, medium or low).
      </p>
      <div className="correction-grid">
        {FIELDS.map((f) => (
          <label key={f} className={WIDE.includes(f) ? "wide" : undefined}>
            <span>{label(f)}</span>
            <input aria-label={label(f)} value={draft[f] ?? ""} onChange={set(f)} />
          </label>
        ))}
        {LISTS.map((f) => (
          <label key={f} className="wide">
            <span>{label(f)}</span>
            <textarea aria-label={label(f)} value={draft[f] ?? ""} onChange={set(f)} />
          </label>
        ))}
      </div>
      {error && (
        <p className="error-text" role="alert">
          {error}
        </p>
      )}
      <div className="run-actions">
        <button type="button" className="primary" onClick={save} disabled={busy}>
          Save corrections
        </button>
        <button type="button" className="secondary" onClick={() => setOpen(false)} disabled={busy}>
          Cancel
        </button>
      </div>
    </section>
  );
}

/** Every correction of the latest read: what was read, what it became, who, when. */
export function CorrectionsList({ corrections }: { corrections: Correction[] }) {
  if (corrections.length === 0) return null;
  return (
    <section className="card same-mail" aria-label="Corrections">
      <h2>Corrections ({corrections.length})</h2>
      <table className="values">
        <thead>
          <tr>
            <th>Value</th>
            <th>Read</th>
            <th>Corrected to</th>
            <th>By</th>
          </tr>
        </thead>
        <tbody>
          {corrections.map((c, i) => (
            <tr key={i}>
              <td>{label(c.field)}</td>
              <td className="pre-wrap">{c.field === "changes" ? asText("changes", c.read_value) : formatValue(c.read_value)}</td>
              <td className="pre-wrap">{c.field === "changes" ? asText("changes", c.new_value) : formatValue(c.new_value)}</td>
              <td className="small">
                {c.corrected_by ?? "—"}, {formatWhen(c.corrected_at)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
