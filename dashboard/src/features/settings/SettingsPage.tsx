import React, { useActionState, useRef, useState } from "react";
import { z } from "zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, ErrorPanel, Field, Panel, Skeleton, useToast } from "../../ui";
import {
  ApiError,
  getBackendHealth,
  getOperatorSession,
  getSettingsAbout,
  login,
  logout,
  SESSION_QUERY_KEY,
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

const LoginSchema = z.object({
  username: z.string().trim().min(1, "Enter your dashboard username.").max(100),
  password: z.string().min(1, "Enter your dashboard password.").max(1024),
});

export function SettingsPage() {
  const { pushToast } = useToast();
  const [testing, setTesting] = useState(false);
  const [rows, setRows] = useState<ConnectionCheckRow[]>([]);
  const [signingOut, setSigningOut] = useState(false);
  const queryClient = useQueryClient();
  const session = useQuery({ queryKey: SESSION_QUERY_KEY, queryFn: getOperatorSession, retry: false });
  const aboutQuery = useQuery({
    queryKey: ["settings-about"],
    queryFn: getSettingsAbout,
    retry: false,
  });
  const signedIn = session.data?.authenticated ?? false;

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<{ username?: string; password?: string }>({});
  const userInputRef = useRef<HTMLInputElement | null>(null);
  const passInputRef = useRef<HTMLInputElement | null>(null);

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

  const [, authFormAction, authPending] = useActionState(async () => {
    const check = LoginSchema.safeParse({ username, password });
    if (!check.success) {
      const nextErrs: { username?: string; password?: string } = {};
      for (const issue of check.error.issues) {
        const key = issue.path[0];
        if (key === "username" && !nextErrs.username) nextErrs.username = issue.message;
        if (key === "password" && !nextErrs.password) nextErrs.password = issue.message;
      }
      setFieldErrors(nextErrs);
      setAuthError(check.error.issues[0]?.message || "Enter valid credentials.");
      requestAnimationFrame(() => {
        if (nextErrs.username) userInputRef.current?.focus();
        else if (nextErrs.password) passInputRef.current?.focus();
      });
      return null;
    }
    setFieldErrors({});
    setAuthError(null);
    try {
      await login(check.data.username, check.data.password);
      await queryClient.invalidateQueries({ queryKey: SESSION_QUERY_KEY });
      setPassword("");
      pushToast({ message: "Signed in.", tone: "pass" });
      return null;
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed.");
      return null;
    }
  }, null);

  const signOut = async () => {
    setSigningOut(true);
    try {
      await logout();
      await queryClient.cancelQueries();
      queryClient.setQueryData(SESSION_QUERY_KEY, {
        authenticated: false,
        development_access: session.data?.development_access ?? false,
      });
      queryClient.removeQueries({
        predicate: ({ queryKey }) => queryKey[0] !== SESSION_QUERY_KEY[0] && queryKey[0] !== "health",
      });
      pushToast({ message: "Signed out.", tone: "neutral" });
    } catch (error) {
      pushToast({ message: error instanceof Error ? error.message : "Sign-out failed.", tone: "critical" });
    } finally {
      setSigningOut(false);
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

      {/* Optional JWT Authentication (when accessing non-loopback or explicit session) */}
      <Panel className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="pg-headline-sm text-[var(--pg-text)] m-0">Dashboard authentication</h2>
            <p className="pg-body-sm text-[var(--pg-text-muted)] m-0 mt-1">
              {session.data?.development_access
                ? "Loopback access is enabled for this development instance."
                : "Sign in with the operator account to access console data."}
            </p>
          </div>
          <Badge
            severity={signedIn ? "PASS" : "INFO"}
            label={signedIn ? "Signed in" : session.data?.development_access ? "Development access" : "Signed out"}
          />
        </div>

        {session.isError && <ErrorPanel message="The operator session could not be checked." onRetry={() => session.refetch()} />}
        {session.isPending ? <Skeleton height="48px" /> : signedIn ? (
          <div>
            <Button
              variant="secondary"
              size="compact"
              pending={signingOut}
              onClick={signOut}
            >
              Sign out
            </Button>
          </div>
        ) : (
          <form action={authFormAction} noValidate className="space-y-4 max-w-[380px]">
            {authError && (
              <div
                role="alert"
                className="p-3 rounded-[8px] border border-[var(--pg-critical)] bg-[var(--pg-critical-tint)] pg-body-sm text-[var(--pg-critical)]"
              >
                {authError}
              </div>
            )}

            <Field
              ref={userInputRef}
              id="settings-auth-user"
              label="Username"
              autoComplete="username"
              disabled={authPending}
              value={username}
              error={fieldErrors.username}
              onChange={(e) => {
                setUsername(e.target.value);
                if (fieldErrors.username && e.target.value.trim()) {
                  setFieldErrors((p) => ({ ...p, username: undefined }));
                }
              }}
            />

            <Field
              ref={passInputRef}
              id="settings-auth-pass"
              label="Password"
              type="password"
              autoComplete="current-password"
              disabled={authPending}
              value={password}
              error={fieldErrors.password}
              onChange={(e) => {
                setPassword(e.target.value);
                if (fieldErrors.password && e.target.value.length > 0) {
                  setFieldErrors((p) => ({ ...p, password: undefined }));
                }
              }}
            />

            <Button type="submit" variant="primary" pending={authPending} pendingText="Signing in…">
              Sign in
            </Button>
          </form>
        )}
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
                ? "Sign in to view active runtime capabilities."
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
