import React, { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, ErrorPanel, Panel, Skeleton, useToast } from "../../ui";
import {
  ApiError,
  getBackendHealth,
  getOperatorToken,
  getSettingsAbout,
  setOperatorToken,
  testBackendConnection,
} from "../../services/api";
import { ThemeSwitch } from "../shell/ThemeSwitch";

interface ConnectionCheckRow {
  request: string;
  status: string;
  responseMs: string;
  requestId: string;
  ok: boolean;
}

export function SettingsPage() {
  const { pushToast } = useToast();
  const [testing, setTesting] = useState(false);
  const [rows, setRows] = useState<ConnectionCheckRow[]>([]);
  const queryClient = useQueryClient();
  const [operatorToken, setOperatorTokenInput] = useState("");
  const [hasOperatorToken, setHasOperatorToken] = useState(() => Boolean(getOperatorToken()));
  const aboutQuery = useQuery({
    queryKey: ["settings-about"],
    queryFn: getSettingsAbout,
    retry: false,
  });

  const runConnectionTest = async () => {
    setTesting(true);
    const checks: ConnectionCheckRow[] = [];

    try {
      const h = await getBackendHealth();
      checks.push({
        request: "GET /api/health",
        status: `${h.status} OK (${h.data.status})`,
        responseMs: `${h.durationMs} ms`,
        requestId: h.requestId,
        ok: true,
      });
    } catch (err) {
      checks.push({
        request: "GET /api/health",
        status: err instanceof ApiError ? `${err.status} Error` : "Network error",
        responseMs: "—",
        requestId: err instanceof ApiError ? err.requestId : "—",
        ok: false,
      });
    }

    try {
      const t = await testBackendConnection();
      checks.push({
        request: "GET /api/test",
        status: `${t.status} OK`,
        responseMs: `${t.durationMs} ms`,
        requestId: t.requestId,
        ok: true,
      });
    } catch (err) {
      checks.push({
        request: "GET /api/test",
        status: err instanceof ApiError ? `${err.status} Error` : "Network error",
        responseMs: "—",
        requestId: err instanceof ApiError ? err.requestId : "—",
        ok: false,
      });
    }

    setRows(checks);
    setTesting(false);
  };

  const saveOperatorToken = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    try {
      setOperatorToken(operatorToken.trim());
      setHasOperatorToken(Boolean(operatorToken.trim()));
      setOperatorTokenInput("");
      void queryClient.invalidateQueries();
      pushToast({ message: "Operator API token saved for this tab.", tone: "pass" });
    } catch (error) {
      pushToast({ message: error instanceof Error ? error.message : "Could not save operator token.", tone: "critical" });
    }
  };

  const clearOperatorToken = () => {
    try {
      setOperatorToken("");
      setHasOperatorToken(false);
      void queryClient.invalidateQueries();
      pushToast({ message: "Operator API token cleared from this tab.", tone: "neutral" });
    } catch (error) {
      pushToast({ message: error instanceof Error ? error.message : "Could not clear operator token.", tone: "critical" });
    }
  };

  return (
    <div className="space-y-6">
      {/* Backend Connection Diagnostics (plain rows per DESIGN.md) */}
      <Panel className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-[18px] leading-[1.3] font-semibold text-[var(--pg-text)] m-0">
              Backend connection diagnostics
            </h2>
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 mt-1">
              Check the health and response time of the PipelineGuard API.
            </p>
          </div>
          <Button
            variant="secondary"
            size="compact"
            pending={testing}
            pendingText="Testing…"
            onClick={runConnectionTest}
          >
            Run connection test
          </Button>
        </div>

        {rows.length > 0 && (
          <div className="pg-table-wrap overflow-x-auto border-t border-[var(--pg-line)] pt-2">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-[var(--pg-line)]">
                  <th className="py-2 pr-3 pg-label-sm text-[var(--pg-text-muted)]">Request</th>
                  <th className="py-2 px-3 pg-label-sm text-[var(--pg-text-muted)]">Status</th>
                  <th className="py-2 px-3 pg-label-sm text-[var(--pg-text-muted)] text-right">Response time</th>
                  <th className="py-2 pl-3 pg-label-sm text-[var(--pg-text-muted)] text-right">Request ID</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--pg-line)]">
                {rows.map((r) => (
                  <tr key={r.request}>
                    <td className="py-2.5 pr-3 text-[12px] pg-mono text-[var(--pg-text)] break-all">
                      {r.request}
                    </td>
                    <td className="py-2.5 px-3 text-[13px] text-[var(--pg-text)] whitespace-nowrap">
                      <span
                        style={{ color: r.ok ? "var(--pg-pass)" : "var(--pg-critical)" }}
                        className="font-medium"
                      >
                        {r.status}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-[13px] pg-tnum text-[var(--pg-text)] text-right whitespace-nowrap">
                      {r.responseMs}
                    </td>
                    <td className="py-2.5 pl-3 text-[12px] pg-mono text-[var(--pg-text-muted)] text-right whitespace-nowrap">
                      {r.requestId}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      {/* Theme & Interface */}
      <Panel className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="pg-headline-sm text-[var(--pg-text)] m-0">Appearance</h2>
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 mt-1">
              Dark is the reference dashboard theme; System follows OS preference.
            </p>
          </div>
          <ThemeSwitch />
        </div>
      </Panel>

      {/* Optional operator API token for protected actions */}
      <Panel className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="pg-headline-sm text-[var(--pg-text)] m-0">Administrator API access (Optional)</h2>
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 mt-1">
              Public repository connection, workflow inspection, and security scans work without a token. An operator token is only required for administrative actions (deleting pipelines, batch Scan All, and updating finding statuses).
            </p>
          </div>
          <Badge
            severity={hasOperatorToken ? "PASS" : "INFO"}
            label={hasOperatorToken ? "Token set for this tab" : "Public access"}
          />
        </div>

        <form onSubmit={saveOperatorToken} className="space-y-3 max-w-[520px]">
          <label htmlFor="operator-api-token" className="pg-label-sm text-[var(--pg-text-muted)] block">
            Operator API token
          </label>
          <input
            id="operator-api-token"
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={operatorToken}
            onChange={(event) => setOperatorTokenInput(event.target.value)}
            placeholder={hasOperatorToken ? "Enter a replacement token" : "Enter the operator token"}
            className="w-full h-10 rounded-[8px] border border-[var(--pg-line)] bg-[var(--pg-panel)] px-3 text-[13px] text-[var(--pg-text)]"
          />
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" variant="primary" disabled={!operatorToken.trim()}>
              Save token for this tab
            </Button>
            {hasOperatorToken && (
            <Button
              variant="secondary"
              size="compact"
              onClick={clearOperatorToken}
            >
              Clear token
            </Button>
            )}
          </div>
        </form>
      </Panel>

      {/* Active Build & Runtime Capabilities (About) */}
      <Panel className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="pg-headline-sm text-[var(--pg-text)] m-0">About</h2>
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 mt-1">
              Active modules and build metadata verified from runtime configuration.
            </p>
          </div>
          {aboutQuery.data && (
            <Badge
              severity="PASS"
              label={`v${aboutQuery.data.version}`}
            />
          )}
        </div>

        {aboutQuery.isError && (
          <ErrorPanel
            message={
              aboutQuery.error instanceof ApiError && aboutQuery.error.status === 401
                ? "Could not load active runtime capabilities."
                : "Could not load active build metadata."
            }
            requestId={aboutQuery.error instanceof ApiError ? aboutQuery.error.requestId : null}
            onRetry={() => aboutQuery.refetch()}
          />
        )}

        {aboutQuery.isPending && <Skeleton height="72px" />}

        {aboutQuery.data && (
          <div className="space-y-4">
            <dl className="grid grid-cols-2 sm:grid-cols-4 gap-3 m-0 text-[13px]">
              <div>
                <dt className="pg-label-sm text-[var(--pg-text-muted)]">Version</dt>
                <dd className="m-0 mt-0.5 pg-mono text-[var(--pg-text)]">{aboutQuery.data.version}</dd>
              </div>
              <div>
                <dt className="pg-label-sm text-[var(--pg-text-muted)]">Commit SHA</dt>
                <dd className="m-0 mt-0.5 pg-mono text-[var(--pg-text)]">{aboutQuery.data.commit_sha}</dd>
              </div>
              <div>
                <dt className="pg-label-sm text-[var(--pg-text-muted)]">Environment</dt>
                <dd className="m-0 mt-0.5 text-[var(--pg-text)]">{aboutQuery.data.environment}</dd>
              </div>
              <div>
                <dt className="pg-label-sm text-[var(--pg-text-muted)]">Database</dt>
                <dd className="m-0 mt-0.5 text-[var(--pg-text)]">{aboutQuery.data.database_backend}</dd>
              </div>
            </dl>

            <div className="border-t border-[var(--pg-line)] pt-3 space-y-2">
              <div className="pg-label-sm text-[var(--pg-text-muted)]">Active capabilities</div>
              <ul className="m-0 pl-5 space-y-1 text-[13px] text-[var(--pg-text)]">
                {aboutQuery.data.active_capabilities
                  .filter((cap) => cap.active)
                  .map((cap) => (
                    <li key={cap.key}>
                      <span className="font-medium">{cap.label}</span>{" "}
                      <span className="text-[var(--pg-text-muted)]">({cap.category})</span>
                    </li>
                  ))}
              </ul>
            </div>
          </div>
        )}
      </Panel>
    </div>
  );
}
