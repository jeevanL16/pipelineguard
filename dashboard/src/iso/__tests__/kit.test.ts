import { describe, expect, it } from "vitest";
import { ISO_TONES, ISO_UNIT, projectIso, sortPainterItems } from "../kit";

describe("isometric kit math and tokens", () => {
  it("computes exact 2:1 projection matching architecture-reference.py", () => {
    const [x0, y0] = projectIso(2, 0, 115, ISO_UNIT);
    expect(x0).toBe(112);
    expect(y0).toBe(56 - 115);

    const [x1, y1] = projectIso(1, 1.5, 0, ISO_UNIT);
    expect(x1).toBe(-28);
    expect(y1).toBe(70);
  });

  it("sorts painter items strictly ascending along diagonal a + b", () => {
    const sorted = sortPainterItems([
      { id: "c", depth: 12 },
      { id: "a", depth: 2 },
      { id: "b", depth: 7 },
    ]);
    expect(sorted.map((s) => s.id)).toEqual(["a", "b", "c"]);
  });

  it("derives severity and panel faces strictly from CSS design tokens", () => {
    expect(ISO_TONES.panel.top).toContain("--pg-iso-top");
    expect(ISO_TONES.critical.left).toContain("color-mix");
    expect(ISO_TONES.primary.right).toContain("color-mix");
  });
});
