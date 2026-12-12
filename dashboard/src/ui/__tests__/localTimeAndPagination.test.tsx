import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LocalTime } from "../LocalTime";
import { getSecurityEvents } from "../../services/api";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("LocalTime and paginated API fetching", () => {
  it("renders local formatted datetime with exact UTC ISO tooltip", () => {
    const html = renderToStaticMarkup(
      <LocalTime iso="2026-12-12T10:15:30Z" mode="datetime" />
    );
    expect(html).toContain("<time");
    expect(html).toContain("dateTime=\"2026-12-12T10:15:30.000Z\"");
    expect(html).toContain("title=\"2026-12-12T10:15:30.000Z UTC\"");
  });

  it("fetches subsequent pages transparently when X-Total-Count exceeds 500", async () => {
    const page1 = Array.from({ length: 500 }, (_, i) => ({
      id: i + 1,
      event_id: `EVT-${i + 1}`,
      pipeline_id: "pipe-scale",
      source: "workflow",
      event_type: "PG-WF-004",
      severity: "MEDIUM",
      risk_score: 50,
      status: "OPEN",
      description: `Event ${i + 1}`,
      created_at: "2026-12-12T10:00:00Z",
    }));
    const page2 = [
      {
        id: 501,
        event_id: "EVT-501",
        pipeline_id: "pipe-scale",
        source: "workflow",
        event_type: "PG-WF-001",
        severity: "CRITICAL",
        risk_score: 95,
        status: "OPEN",
        description: "Event 501",
        created_at: "2026-12-12T10:00:00Z",
      },
    ];

    const fetchMock = vi.fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify(page1), {
          status: 200,
          headers: { "Content-Type": "application/json", "X-Total-Count": "501" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify(page2), {
          status: 200,
          headers: { "Content-Type": "application/json", "X-Total-Count": "501" },
        })
      );

    vi.stubGlobal("fetch", fetchMock);
    const items = await getSecurityEvents("pipe-scale");
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(items).toHaveLength(501);
    expect(items[500]?.event_id).toBe("EVT-501");
  });
});
