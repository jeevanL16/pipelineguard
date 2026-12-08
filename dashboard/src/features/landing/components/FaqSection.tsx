import React, { useId, useState } from "react";
import { Plus } from "lucide-react";

const FAQS = [
  ["What repository access does PipelineGuard need?", "Repository lookup checks public branches and workflow paths. For private repositories, run the scanner in your CI runner and submit findings with its scoped scanner token."],
  ["What runs in the browser?", "The workflow playground and SHA-256 verifier process inputs locally. The server stores pipeline records, findings, and audit history."],
  ["How are secrets handled?", "The scanner redacts secret values before it submits findings. Findings include rule identifiers and file locations so you can investigate them in your repository."],
  ["How is this different from a YAML linter?", "A syntax linter checks formatting. PipelineGuard also checks execution triggers, permissions, how inputs reach commands, and whether third-party actions are pinned."],
] as const;

export function FaqSection() {
  const id = useId();
  const [expanded, setExpanded] = useState<number | null>(null);

  return (
    <section id="faq" className="pg-container pg-faq" aria-labelledby="faq-title">
      <div className="pg-faq-intro">
        <h2 id="faq-title" className="pg-headline-lg">Questions</h2>
        <p className="pg-body-md pg-muted">Repository access, local scanning, and finding data.</p>
      </div>
      <div className="pg-accordion">
        {FAQS.map(([question, answer], index) => {
          const open = expanded === index;
          const triggerId = `${id}-question-${index}`;
          const panelId = `${id}-answer-${index}`;
          return (
            <div key={question} className="pg-accordion-item">
              <h3>
                <button id={triggerId} type="button" aria-expanded={open} aria-controls={panelId}
                  onClick={() => setExpanded(open ? null : index)}>
                  {question}<Plus size={20} strokeWidth={1.5} aria-hidden="true" />
                </button>
              </h3>
              <div id={panelId} role="region" aria-labelledby={triggerId} aria-hidden={!open}
                inert={!open} className="pg-accordion-answer" data-open={open}>
                <div><p className="pg-body-md pg-muted">{answer}</p></div>
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
