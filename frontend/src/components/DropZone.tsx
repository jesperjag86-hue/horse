import { useRef, useState, type DragEvent } from "react";
import { formatBytes } from "../format";

interface Props {
  maxBytes: number;
  onPair: (old: File, next: File) => void;
  onRejected: (messages: string[]) => void;
}

function isPdf(file: File): boolean {
  return file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
}

/** Drop or choose two policy PDFs: the one whose name sorts first is the old policy
 * (policy_2026.pdf before policy_2027.pdf), as the mail handler does. */
export function DropZone({ maxBytes, onPair, onRejected }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  function accept(list: FileList | null) {
    const files = Array.from(list ?? []);
    const rejected: string[] = [];
    const pdfs = files.filter((file) => {
      if (!isPdf(file)) {
        rejected.push(`${file.name}: not a PDF`);
        return false;
      }
      if (file.size > maxBytes) {
        rejected.push(`${file.name}: larger than ${formatBytes(maxBytes)}`);
        return false;
      }
      return true;
    });
    if (pdfs.length !== 2 && rejected.length === 0) rejected.push("Choose two PDFs: the old and the new policy.");
    if (rejected.length) return onRejected(rejected);
    const [old, next] = [...pdfs].sort((a, b) => a.name.localeCompare(b.name));
    onPair(old, next);
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    accept(event.dataTransfer.files);
  }

  return (
    <div
      className={`dropzone${dragging ? " dragging" : ""}`}
      role="button"
      tabIndex={0}
      aria-label="Upload two policy PDFs"
      onClick={() => input.current?.click()}
      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={onDrop}
    >
      <p className="dropzone-title">Drop the old and the new policy here</p>
      <p className="muted">
        or click to choose two PDFs (up to {formatBytes(maxBytes)} each). The name that sorts first is the old one.
      </p>
      <input
        ref={input}
        data-testid="file-input"
        type="file"
        accept="application/pdf,.pdf"
        multiple
        hidden
        onChange={(e) => {
          accept(e.target.files);
          e.target.value = "";
        }}
      />
    </div>
  );
}
