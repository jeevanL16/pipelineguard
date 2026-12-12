import React, { useState } from "react";
import { Copy } from "lucide-react";

export function CopyButton({ value, label, text }: { value: string; label: string; text?: string }) {
  const [feedback, setFeedback] = useState("");
  return <span className="inline-flex flex-wrap items-center gap-1">
    <button type="button" className="pg-control inline-flex items-center gap-2 px-2 pg-label-sm pg-muted cursor-pointer"
    aria-label={label} title={label} onClick={async () => {
      try {
        await navigator.clipboard.writeText(value);
        setFeedback("Copied");
      } catch {
        setFeedback("Clipboard unavailable");
      }
    }}>
    <Copy size={15} strokeWidth={1.5} aria-hidden="true" />
      {text && <span>{text}</span>}
    </button>
    {feedback && <span role="status" className="pg-label-sm pg-muted">{feedback}</span>}
  </span>;
}
