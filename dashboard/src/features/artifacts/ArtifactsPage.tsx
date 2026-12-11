import React, { useMemo, useState } from "react";
import { useNavigate, useOutletContext } from "react-router-dom";
import { Copy } from "lucide-react";
import { z } from "zod";
import type { DashboardOutletContext } from "../shell/DashboardShell";
import {
  Badge,
  Button,
  ErrorPanel,
  Field,
  IsoEmptyGate,
  Panel,
  Seal,
  Skeleton,
  SeverityEdgeRow,
} from "../../ui";
import { getSeverityMeta } from "../../rules/severity";
import { formatShortAge, inferRuleForEvent, splitFindingDescription } from "../findings/utils";
import { useFindingsQuery } from "../findings/queries";

function DigestCopyChip({ digest, label }: { digest: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  const shortHex = digest.slice(0, 12);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(digest);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore non-HTTPS clipboard denial
    }
  };

  return (
    <span className="inline-flex items-center gap-2 rounded-[5px] px-2 py-1 border border-[var(--pg-line)] bg-[var(--pg-canvas)] text-[12px] pg-mono pg-tnum">
      {label && <span className="text-[var(--pg-text-muted)] font-sans">{label}</span>}
      <span title={digest} className="text-[var(--pg-text)] select-all">
        {shortHex}
      </span>
      <button
        type="button"
        onClick={handleCopy}
        aria-label={copied ? "Digest copied" : "Copy full 64-character SHA-256 digest"}
        className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-[4px] bg-[var(--pg-panel)] text-[var(--pg-text-muted)] hover:text-[var(--pg-text)] border border-[var(--pg-line)] text-[12px] leading-none cursor-pointer"
      >
        <Copy size={12} strokeWidth={1.5} />
        <span>{copied ? "Copied" : "Copy"}</span>
      </button>
    </span>
  );
}

const Sha256Schema = z
  .string()
  .trim()
  .regex(/^[0-9a-fA-F]{64}$/, "Expected hash must be 64 hexadecimal SHA-256 characters.");

interface VerificationRecord {
  artifactName: string;
  outcome: "MATCH" | "MISMATCH" | "ERROR";
  decision: "PASS" | "BLOCK";
  expectedHash: string;
  actualHash: string | null;
  error?: string;
}

async function computeBufferSha256(buf: ArrayBuffer): Promise<string> {
  const hashBuf = await crypto.subtle.digest("SHA-256", buf);
  return Array.from(new Uint8Array(hashBuf))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

export function ArtifactsPage() {
  const navigate = useNavigate();
  const { selectedPipelineId } = useOutletContext<DashboardOutletContext>();
  const eventsQuery = useFindingsQuery(selectedPipelineId);
  const artifactFindings = useMemo(() => {
    const events = eventsQuery.data ?? [];
    return events.filter(
      (e) =>
        e.source?.toLowerCase().includes("artifact") ||
        e.event_type?.toLowerCase().includes("artifact") ||
        e.event_type?.toLowerCase().includes("tamper")
    );
  }, [eventsQuery.data]);

  const [artifactName, setArtifactName] = useState("build-artifact.txt");
  const [payloadText, setPayloadText] = useState("pipelineguard-release-v2.0\n");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [expectedHash, setExpectedHash] = useState("");
  const [hashError, setHashError] = useState<string | null>(null);
  const [verifying, setVerifying] = useState(false);
  const [result, setResult] = useState<VerificationRecord | null>(null);
  const [history, setHistory] = useState<Array<VerificationRecord & { checkedAt: string }>>([]);

  const fillActualHashForDemo = async () => {
    const buf = selectedFile
      ? await selectedFile.arrayBuffer()
      : new TextEncoder().encode(payloadText).buffer;
    const hex = await computeBufferSha256(buf);
    setExpectedHash(hex);
    setHashError(null);
  };

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = Sha256Schema.safeParse(expectedHash);
    if (!parsed.success) {
      setHashError(parsed.error.issues[0]?.message || "Invalid SHA-256 digest.");
      return;
    }
    setHashError(null);
    setVerifying(true);
    try {
      const normalizedExpected = expectedHash.trim().toLowerCase();
      const buf = selectedFile
        ? await selectedFile.arrayBuffer()
        : new TextEncoder().encode(payloadText).buffer;
      const actual = await computeBufferSha256(buf);
      const name = selectedFile ? selectedFile.name : artifactName || "inline-payload";

      const outcomeRecord: VerificationRecord =
        actual === normalizedExpected
          ? {
              artifactName: name,
              outcome: "MATCH",
              decision: "PASS",
              expectedHash: normalizedExpected,
              actualHash: actual,
            }
          : {
              artifactName: name,
              outcome: "MISMATCH",
              decision: "BLOCK",
              expectedHash: normalizedExpected,
              actualHash: actual,
            };
      setResult(outcomeRecord);
      setHistory((prev) => [
        { ...outcomeRecord, checkedAt: new Date().toLocaleTimeString() },
        ...prev.slice(0, 9),
      ]);
    } catch (err) {
      setResult({
        artifactName: selectedFile?.name || artifactName,
        outcome: "ERROR",
        decision: "BLOCK",
        expectedHash,
        actualHash: null,
        error: err instanceof Error ? err.message : "Unable to read artifact bytes.",
      });
    } finally {
      setVerifying(false);
    }
  };

  return (
    <div className="space-y-6">

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <Panel className="lg:col-span-7">
          <form onSubmit={handleVerify} className="space-y-4">
            <h2 className="pg-headline-sm text-[var(--pg-text)] m-0">
              Verify artifact SHA-256 digest
            </h2>

            <div className="space-y-1.5">
              <label
                htmlFor="artifact-file-input"
                className="block pg-label-md text-[var(--pg-text)]"
              >
                Artifact file (optional, overrides text payload)
              </label>
              <input
                id="artifact-file-input"
                type="file"
                onChange={(e) => {
                  const file = e.target.files?.[0] ?? null;
                  setSelectedFile(file);
                  if (file) setArtifactName(file.name);
                }}
                className="block w-full pg-body-sm text-[var(--pg-text-muted)] file:mr-3 file:py-2 file:px-3 file:rounded-[8px] file:border file:border-[var(--pg-line-strong)] file:bg-[var(--pg-raised)] file:text-[var(--pg-text)] file:cursor-pointer"
              />
            </div>

            {!selectedFile && (
              <div className="space-y-1.5">
                <label
                  htmlFor="artifact-payload-text"
                  className="block pg-label-md text-[var(--pg-text)]"
                >
                  Or inline artifact content
                </label>
                <textarea
                  id="artifact-payload-text"
                  rows={3}
                  value={payloadText}
                  onChange={(e) => setPayloadText(e.target.value)}
                  className="w-full p-3 rounded-[8px] bg-[var(--pg-canvas)] border border-[var(--pg-line-strong)] text-[var(--pg-text)] pg-code-sm"
                />
              </div>
            )}

            <Field
              id="artifact-expected-hash"
              label="Trusted expected SHA-256 hash"
              placeholder="64 hexadecimal characters"
              value={expectedHash}
              error={hashError}
              spellCheck={false}
              autoCapitalize="off"
              onChange={(e) => {
                setExpectedHash(e.target.value);
                if (hashError && Sha256Schema.safeParse(e.target.value).success) {
                  setHashError(null);
                }
              }}
            />

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <Button variant="secondary" size="compact" onClick={fillActualHashForDemo}>
                Compute hash from input
              </Button>
              <Button
                type="submit"
                variant="primary"
                pending={verifying}
                pendingText="Hashing…"
              >
                Verify digest
              </Button>
            </div>
          </form>
        </Panel>

        <Panel className="lg:col-span-5 space-y-4">
          <h2 className="text-[18px] leading-[1.3] font-semibold text-[var(--pg-text)] m-0">
            Verification outcome
          </h2>

          {!result ? (
            <div className="space-y-3 py-2">
              {artifactFindings.length === 0 && <IsoEmptyGate />}
              <p className="pg-body-sm text-[var(--pg-text-muted)] m-0">
                Select an artifact or enter text plus a trusted SHA-256 hash to run a fail-closed digest comparison.
              </p>
            </div>
          ) : (
            (() => {
              const isMatch = result.outcome === "MATCH";
              const meta = getSeverityMeta(isMatch ? "PASS" : "CRITICAL");
              return (
                <div
                  className="rounded-[10px] overflow-hidden flex"
                  style={{ backgroundColor: meta.tintVar }}
                >
                  <div
                    aria-hidden="true"
                    className="w-[4px] shrink-0"
                    style={{ backgroundColor: meta.fgVar }}
                  />
                  <div className="flex-1 min-w-0 p-4 space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[15px] font-semibold pg-mono text-[var(--pg-text)] truncate">
                        {result.artifactName}
                      </span>
                      {isMatch ? (
                        <Badge severity="PASS" label="MATCH · PASS" />
                      ) : (
                        <Badge severity="CRITICAL" label={`${result.outcome} · BLOCK`} />
                      )}
                    </div>

                    {isMatch && result.actualHash && (
                      <div>
                        <Seal digest={result.actualHash} label="Verified" animate />
                      </div>
                    )}

                    <div className="flex flex-wrap gap-2 pt-1">
                      <DigestCopyChip digest={result.expectedHash} label="Expected" />
                      {result.actualHash && !isMatch && (
                        <DigestCopyChip digest={result.actualHash} label="Computed" />
                      )}
                    </div>

                    {result.error && (
                      <p className="text-[var(--pg-critical)] pg-body-sm m-0">{result.error}</p>
                    )}
                  </div>
                </div>
              );
            })()
          )}

          {eventsQuery.isError && <ErrorPanel message="Recorded artifact findings could not be loaded."
            onRetry={() => eventsQuery.refetch()} />}
          {eventsQuery.isLoading && <Skeleton height="48px" />}
          {artifactFindings.length > 0 && (
            <div className="pt-3 border-t border-[var(--pg-line)] space-y-2">
              <div className="pg-label-sm text-[var(--pg-text-muted)]">
                Recorded tamper events ({artifactFindings.length})
              </div>
              <ul className="m-0 p-0 list-none divide-y divide-[var(--pg-line)] border border-[var(--pg-line)] rounded-[10px] overflow-hidden">
                {artifactFindings.map((evt) => {
                  const rule = inferRuleForEvent(evt);
                  const split = splitFindingDescription(evt);
                  const ts = evt.timestamp || evt.created_at;
                  return (
                    <li key={evt.event_id}>
                      <SeverityEdgeRow
                        severity={evt.severity}
                        title={split.headline}
                        ruleOrEventId={rule?.id ?? evt.event_id}
                        pipelineId={evt.pipeline_id}
                        ageLabel={formatShortAge(ts)}
                        timestamp={ts}
                        onClick={() =>
                          navigate(`/app/findings?finding=${encodeURIComponent(evt.event_id)}`)
                        }
                      />
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </Panel>
      </div>

      {history.length > 0 && (
        <Panel padding="none" className="overflow-hidden">
          <div className="px-5 py-3.5 border-b border-[var(--pg-line)] flex items-center justify-between">
            <h2 className="pg-headline-sm text-[var(--pg-text)] m-0">Session verification log</h2>
            <span className="pg-data-md text-[var(--pg-text-muted)] pg-tnum">{history.length} checked</span>
          </div>
          <div className="pg-table-wrap overflow-x-auto">
            <table className="w-full border-collapse text-left">
              <thead className="border-b border-[var(--pg-line)] bg-[var(--pg-panel)]">
                <tr>
                  <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Artifact</th>
                  <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Outcome</th>
                  <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)]">Computed digest</th>
                  <th className="py-2.5 px-4 pg-label-sm text-[var(--pg-text-muted)] text-right">Checked</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--pg-line)]">
                {history.map((item, idx) => (
                  <tr key={`${item.artifactName}-${idx}`} className="hover:bg-[var(--pg-raised)]/50 transition-colors">
                    <td className="py-2.5 px-4 pg-code-sm text-[var(--pg-text)]">{item.artifactName}</td>
                    <td className="py-2.5 px-4">
                      <Badge
                        severity={item.outcome === "MATCH" ? "PASS" : "CRITICAL"}
                        label={`${item.outcome} · ${item.decision}`}
                      />
                    </td>
                    <td className="py-2.5 px-4">
                      {item.actualHash ? (
                        item.outcome === "MATCH" ? (
                          <Seal digest={item.actualHash} label="Verified" />
                        ) : (
                          <DigestCopyChip digest={item.actualHash} />
                        )
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="py-2.5 px-4 pg-data-md text-[var(--pg-text-muted)] text-right pg-tnum">
                      {item.checkedAt}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </div>
  );
}
