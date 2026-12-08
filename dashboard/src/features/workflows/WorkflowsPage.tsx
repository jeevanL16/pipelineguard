import React from "react";
import { NavLink, useSearchParams } from "react-router-dom";
import { WORKFLOW_RULES } from "../../rules/registry";
import type { RuleCategory, Severity } from "../../rules/schemas";
import { getSeverityMeta } from "../../rules/severity";
import { Badge, Chip, EmptyState, MonoChip, Panel } from "../../ui";
import { buttonClasses } from "../../ui/Button";
import { TablePager, useTablePage } from "../../ui/TablePager";

const SEVERITIES: readonly Severity[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW"];
const CATEGORIES: readonly { key: RuleCategory; label: string }[] = [
  { key: "injection", label: "Injection" },
  { key: "permissions", label: "Permissions" },
  { key: "commands", label: "Commands" },
  { key: "network", label: "Network" },
  { key: "modification", label: "Persistence" },
  { key: "supply_chain", label: "Supply chain" },
];

export function WorkflowsPage() {
  const [filters, setFilters] = useSearchParams();
  const selectedSevs = SEVERITIES.filter((value) => filters.getAll("severity").includes(value));
  const selectedCats = CATEGORIES.map((category) => category.key).filter((value) => filters.getAll("category").includes(value));

  const toggleFilter = (key: "severity" | "category", value: string) => {
    const next = new URLSearchParams(filters);
    if (next.getAll(key).includes(value)) next.delete(key, value);
    else next.append(key, value);
    setFilters(next);
  };

  const clearFilters = () => {
    setFilters({});
  };

  const rules = WORKFLOW_RULES.filter((r) => r.category !== "system").filter((r) => {
      const sevOk = selectedSevs.length === 0 || selectedSevs.includes(r.severity);
      const catOk = selectedCats.length === 0 || selectedCats.includes(r.category);
      return sevOk && catOk;
  });

  const hasFilters = selectedSevs.length > 0 || selectedCats.length > 0;
  const { rows: visibleRules, ...pager } = useTablePage(rules);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 max-w-[42rem]">
          Deterministic AST and pattern inspection rules ({rules.length} active) from{" "}
          <span className="pg-code-sm text-[var(--pg-text)]">security/workflow/rules.py</span>.
        </p>
        <NavLink to="/#playground" className={buttonClasses("secondary", "compact")}>
          Test YAML in Playground
        </NavLink>
      </div>

      <div className="flex flex-wrap items-center gap-4">
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by severity">
          <span className="pg-label-sm text-[var(--pg-text-muted)] mr-1">Severity</span>
          {SEVERITIES.map((sev) => (
            <Chip
              key={sev}
              selected={selectedSevs.includes(sev)}
              onClick={() => toggleFilter("severity", sev)}
            >
              {sev.charAt(0) + sev.slice(1).toLowerCase()}
            </Chip>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by category">
          <span className="pg-label-sm text-[var(--pg-text-muted)] mr-1">Category</span>
          {CATEGORIES.map((cat) => (
            <Chip
              key={cat.key}
              selected={selectedCats.includes(cat.key)}
              onClick={() => toggleFilter("category", cat.key)}
            >
              {cat.label}
            </Chip>
          ))}
        </div>
      </div>

      {rules.length === 0 ? (
        <EmptyState
          title="No workflow rules match these filters"
          description="Clear the severity or category chips to inspect all 23 deterministic workflow checks."
          actionLabel={hasFilters ? "Clear filters" : undefined}
          onAction={hasFilters ? clearFilters : undefined}
        />
      ) : (
        <Panel padding="none" className="overflow-hidden">
          {/* Mobile & narrow cards (< 768px) */}
          <ul className="md:hidden m-0 p-0 list-none divide-y divide-[var(--pg-line)]">
            {visibleRules.map((r) => {
              const meta = getSeverityMeta(r.severity);
              return (
                <li key={r.id} className="p-4 flex items-start gap-3">
                  <span
                    aria-hidden="true"
                    className="w-[3px] self-stretch min-h-[44px] rounded-[1.5px] shrink-0"
                    style={{ backgroundColor: meta.fgVar }}
                  />
                  <div className="min-w-0 flex-1 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <MonoChip>{r.id}</MonoChip>
                        <span className="text-[12px] pg-mono text-[var(--pg-text-muted)]">
                          {r.cwe}
                        </span>
                      </div>
                      <Badge severity={r.severity} />
                    </div>
                    <div className="text-[15px] leading-[1.35] font-semibold text-[var(--pg-text)]">
                      {r.title}
                    </div>
                    <p className="text-[13px] text-[var(--pg-text-muted)] m-0">
                      {r.description}
                    </p>
                    <div className="text-[12px] pg-mono text-[var(--pg-text-muted)]">
                      {r.action} · {r.fixSummary}
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>

          {/* Desktop sticky table (>= 768px) with 3px severity edges and >= 12px mono floor */}
          <div className="hidden md:block pg-table-wrap" role="region" aria-label="Workflow rules table" tabIndex={0}>
            <table className="w-full border-collapse text-left">
              <thead className="bg-[var(--pg-panel)] border-b border-[var(--pg-line)]">
                <tr>
                  <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Rule</th>
                  <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Severity</th>
                  <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Action</th>
                  <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Check</th>
                  <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Remediation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--pg-line)]">
                {visibleRules.map((r) => {
                  const meta = getSeverityMeta(r.severity);
                  return (
                    <tr key={r.id} className="hover:bg-[var(--pg-raised)]/50 transition-colors">
                      <td className="py-3 px-4 align-top whitespace-nowrap">
                        <div className="flex items-center gap-3">
                          <span
                            aria-hidden="true"
                            className="w-[3px] h-10 rounded-[1.5px] shrink-0"
                            style={{ backgroundColor: meta.fgVar }}
                          />
                          <div className="space-y-1">
                            <MonoChip>{r.id}</MonoChip>
                            <div className="text-[12px] pg-mono text-[var(--pg-text-muted)]">
                              {r.cwe}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="py-3 px-4 align-top whitespace-nowrap">
                        <Badge severity={r.severity} />
                      </td>
                      <td className="py-3 px-4 align-top whitespace-nowrap">
                        <MonoChip>{r.action}</MonoChip>
                      </td>
                      <td className="py-3 px-4 align-top min-w-[240px]">
                        <div className="text-[15px] leading-[1.35] font-semibold text-[var(--pg-text)]">
                          {r.title}
                        </div>
                        <div className="text-[13px] text-[var(--pg-text-muted)] mt-0.5">
                          {r.description}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-[13px] text-[var(--pg-text-muted)] align-top min-w-[200px]">
                        {r.fixSummary}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <TablePager {...pager} />
        </Panel>
      )}
    </div>
  );
}
