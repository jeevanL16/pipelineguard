---
version: alpha
name: PipelineGuard Gatehouse
description: Design system for the PipelineGuard landing page and dashboard. Evidence-first, calm, dense where analysts work and quiet everywhere else. The product is the visual; nothing is decoration.
---

# PipelineGuard design system: Gatehouse (v2)

Last reviewed 2026-12-12. Built on the v1 Gatehouse concept and the current frontend catalog, then extended after checking the DESIGN.md spec, current browser support and current form-UX research (see Sources).

## Overview

**Concept.** A pipeline is a sequence of gates. PipelineGuard is the inspector at each gate: it reads the workflow, checks the secrets, verifies the artifact and writes down what it decided. The interface behaves like an inspection record, not a sci-fi control room. Its working vocabulary is lines of YAML, findings, fixes, digests and a signed-off record.

**What "non-AI" means here.** Two things. First, no AI claims, sparkle icons, chat widgets or "AI-powered" copy anywhere. Second, none of the visual tells of generated pages: glass cards, gradient text, glow, identical rounded card grids, fade-and-slide on every section, tracked-out all-caps eyebrows, numbered lists that are not sequences. Beauty comes from real content (actual YAML, actual findings, actual digests), precise type, tonal depth and one well-made animated moment.

**Audience.** Developers and security engineers who read YAML for a living and distrust security marketing. They want to see a real finding on a real line before they read a claim, and they want to try the tool before they sign up.

**Feel.** Precise, calm, dense where people work (tables, findings), spacious where people decide (landing page, forms). Nothing glows, pulses, floats or loops.

**Product evidence.** The hero shows a labeled sample scan from the Python workflow scanner. The original and corrected workflows display reported findings, source lines, risk scores, gate decisions and computed hashes. The Playground accepts editable YAML and uses the browser rule engine.

**Colour meaning.** Verdigris (the brand colour) appears only when something is verified, protected or actionable. Warm severity colours mean stop. The two never swap roles, so the colour of a thing always tells you its state.

**What changes from the current frontend** (cyber-dark glass, cyan/indigo/rose, pulsing radar dots):

| Current | Gatehouse |
|---|---|
| `#0a0e17` navy canvas, cyan and indigo gradients | Petrol-slate canvas, one brand colour, no gradients |
| Glassmorphic cards, glow, blur | Tonal layers and 1px lines; shadow only on overlays |
| Pulsing "Live Guard Active", radar pulse, "Telemetry Live" | Static status plus "Updated 12s ago". No idle motion |
| Hero banner with a big risk number | "Needs attention" queue ranked by severity, then age |
| Dual-area gradient chart | One gate threshold and the last matching recorded scan per pipeline |
| Eight page names in the tree, ten in the sidebar, two names per page | One canonical name per concept (see Voice) |
| Custom history manager in `App.jsx` | URL-driven router, lazy route per feature |
| One central `useDashboardData` hook | Per-feature queries with background refresh and optimistic updates |
| Static marketing sections | A working demo (hero scan) and a working tool (Playground) |

GitHub Actions workflow rules and guidance come from the Python registry. The build generates the hero and graph data from the same fixture pair. The repository form and live console use the existing API.

## Colors

Dark is the reference theme for the dashboard. Both themes ship from the same token names, follow `prefers-color-scheme`, and have a three-way toggle (System, Light, Dark). The landing hero code panel stays dark in both themes. Top-level `primary`, `primary-hover` and `on-primary` are the dark-theme values; `colors.light.*` overrides them.

The source of truth is [tokens.css](dashboard/src/styles/tokens.css). Dark mode uses canvas `#0B0F14`, panel `#11161D`, raised surface `#161D26`, borders `#1F2933`, text `#E6EDF3`, and muted text `#8B98A5`. Light mode uses cool off-white canvas, white panels, and dark ink. Both use the same roles with theme-specific values.

Use one restrained teal accent for links, focus, active stages, and primary actions. Critical red, high orange, medium amber, and low blue have distinct labels and shapes. Green is reserved for passing checks. The threshold marker uses the dedicated amber `--pg-gate` token. Use 1px borders and 4px or 6px surface corners. Overlay shadows are subtle. Navigation uses an opaque surface.

Graph labels are HTML at 12px or larger, with wrapping payloads and orthogonal SVG connectors. Text must reach 4.5:1 contrast and meaningful graphics must reach 3:1 in both themes. Dim the backing surface of inactive nodes so labels keep their contrast. Adjacent section content stays within a 96px vertical gap.

## Console evidence

Show real counts in a compact stat strip and derive gate decisions from completed scans. Mark scores of 70 or higher as BLOCK, show the scan time and commit SHA, and leave the decision unavailable without a matching run. Group the queue into Act now, Investigate, and Info. Keep severity distribution, top rules and recorded workflow files visible. The findings drawer presents Evidence, Rule guidance, Fix and History in reading order.

## Typography

One family for reading, one for literal machine strings. The headline itself is the visual element on the landing page.

- **Inter** for headlines, interface and body. Display sizes use weight 600 with tight tracking. Below 640px use the `-sm` variants of display-xl, display-lg and headline-lg.
- **JetBrains Mono** only for things that are literally code or machine output: YAML, commands, SHA-256 digests, run IDs, rule IDs. Never for generic labels or decoration.
- Sentence case everywhere. No all-caps labels, no tracked-out eyebrows.
- Line length under 68 characters for prose. Tables use tabular numerals.
- Self-host Latin Inter and JetBrains Mono with `font-display: swap`. Preload the shared variable Inter file and use metric-matched fallbacks.
- Code uses ligatures off. Line numbers in code are `text-muted`, right-aligned, non-selectable.

```yaml
typography:
  display-xl:
    fontFamily: Inter
    fontSize: 64px
    fontWeight: 600
    lineHeight: 1.02
    letterSpacing: -0.03em
  display-lg:
    fontFamily: Inter
    fontSize: 48px
    fontWeight: 600
    lineHeight: 1.05
    letterSpacing: -0.025em
  headline-lg:
    fontFamily: Inter
    fontSize: 32px
    fontWeight: 600
    lineHeight: 1.15
    letterSpacing: -0.02em
  headline-md:
    fontFamily: Inter
    fontSize: 24px
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: -0.015em
  headline-sm:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: 600
    lineHeight: 1.3
  body-lg:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: 400
    lineHeight: 1.6
  body-md:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: 400
    lineHeight: 1.6
  body-sm:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.5
  label-lg:
    fontFamily: Inter
    fontSize: 15px
    fontWeight: 500
    lineHeight: 1
  label-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: 500
    lineHeight: 1.2
  label-sm:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: 500
    lineHeight: 1.2
    letterSpacing: 0.01em
  data-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: 500
    lineHeight: 1.4
    fontFeature: "'tnum' 1"
  code-md:
    fontFamily: JetBrains Mono
    fontSize: 14px
    fontWeight: 400
    lineHeight: 1.65
  code-sm:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: 400
    lineHeight: 1.5
  display-xl-sm:
    fontFamily: Inter
    fontSize: 40px
    fontWeight: 600
    lineHeight: 1.05
    letterSpacing: -0.03em
  display-lg-sm:
    fontFamily: Inter
    fontSize: 34px
    fontWeight: 600
    lineHeight: 1.1
    letterSpacing: -0.025em
  headline-lg-sm:
    fontFamily: Inter
    fontSize: 26px
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: -0.02em
```

## Layout

Fixed max-width content (1200px) on the landing page, fluid full-width on the dashboard. Left-aligned text everywhere; nothing is justified, and only the final call to action is centered. 4px base unit; section spacing 96px on the landing page (64px below 640px), 24px between dashboard panels. Design the 360px layout first.

```yaml
spacing:
  base: 4px
  xs: 4px
  sm: 8px
  md: 16px
  lg: 24px
  xl: 40px
  2xl: 64px
  section: 96px
  gutter: 24px
  margin: 24px
  content-max: 1200px
  prose-max: 40rem
  sidebar: 232px
  sidebar-collapsed: 56px
  row-compact: 28px
  row-default: 36px
  row-comfortable: 44px
```

Breakpoints: `sm` below 640px (single column, drawer navigation), `md` 640 to 1023px, `lg` 1024 to 1279px, `xl` 1280px and up. Hero panels sit side by side from `lg` (code 7 columns, findings 5) and stack below it. Wide content (code, tables) scrolls inside its own container; the page body never scrolls sideways. Respect safe-area insets on phones.

## Elevation & Depth

Depth comes from tonal layers: canvas, then panel, then raised. Separation is a 1px `line`, not a shadow. Only overlays (dialog, drawer, command palette, toast) get a shadow, `0 4px 12px #0005` in dark and `0 4px 12px #10201f26` in light, over a flat `scrim`. No backdrop blur on cards, no glow, no gradient washes, no noise textures. Illustrations may use a flat, hard-edged contact polygon at 7% ink opacity under plates. No blur, no glow, no lights.

## Shapes

Radius follows hierarchy rather than one value everywhere. Inline code, chips, badges and the seal use `sm`, controls use `md`, panels and dialogs use `lg`. Tables inside a panel have square cell edges. Drawers are square on the screen edge. Status dots are `full`. Severity icon shapes are fixed (see Components) and never rounded into circles.

```yaml
rounded:
  none: 0px
  sm: 4px
  md: 8px
  lg: 14px
  full: 9999px
```

## Motion and micro-interaction

Use the timing tokens in tokens.css. Press and focus feedback take 120 ms, short swaps and exits take 200 ms, entrances take 320 ms, and a count-up finishes within 600 ms. Stagger siblings by 48 ms with an 8 px entrance distance. Enter with ease-out, exit with ease-in, and move with the standard curve. Route changes fade in 150 ms.

Animate transform and opacity. Keep the scan-gate marker fixed and grow the fill to the recorded score. Style focus immediately. Show the final, accessible number throughout a visual count-up. The hero switches between generated scanner results for the sample and corrected workflows. Pipeline scanning and batch progress use the API's queued IDs and terminal scan states.

Keep content visible before motion starts. Section reveals use CSS view timelines with a nonzero duration and an IntersectionObserver fallback. IntersectionObserver also pauses offscreen graphs. The document visibility event pauses background motion and the toolbar pause control applies to the current page and follows the user between routes. Reduced-motion mode removes non-essential animations. Loaders may shimmer while real work is outstanding. Avoid idle loops, flashing and parallax.

## Voice & Content Strategy

- **Tone of voice:** plain, specific, calm. Say what the tool checks and what it found. No "AI-powered", no "next-generation", no exclamation marks, no fear copy.
- **Capitalization:** sentence case in headings, buttons, labels and menus.
- **Terminology, one word per concept:**

| Use | Replaces |
|---|---|
| Findings | Threat events, Threats |
| Incidents | Incident desk |
| Workflows | Workflow guard, Workflow security |
| Secrets | Secrets scanner |
| Artifacts | Artifact integrity |
| Pipelines, Runs | (unchanged) |
| Audit log | Audit ledger |
| Rule (`PG-WF-003`) | Check, detector |

- **Buttons name the outcome:** "Connect repository", "Mark resolved", "Run scan again", "Show fix". Never "Submit" or "OK". The toast repeats the verb: "Repository connected".
- **Errors** say what failed and what to do next, without apologizing: "Branch `main` was not found in acme/api. Check the name or pick another branch."
- **Empty states** say what belongs there and give the action: "No pipelines yet. Connect a repository to start scanning its workflows."
- **Numbers and time:** `YYYY-MM-DD` in tables, relative time ("3m ago") in feeds, digests shortened to the first 12 characters with a copy button for the full value.
- **No invented proof.** Until real customers exist, the proof line states what the product checks today. No fake logos, quotes or statistics. The hero workflow is labelled "Sample workflow".
- **Claims must match behavior.** "Runs in your browser", "Nothing is uploaded" and "Read-only access" are written only when they are literally true.

Landing copy to start from (edit to match the real rules):

- Headline: "Catch risky workflow changes before they run."
- Sub: "PipelineGuard reads your GitHub Actions workflows, flags unpinned actions, exposed secrets and unverified artifacts, and records every decision in an audit log."
- Buttons: "Connect repository" (primary), "Scan a workflow here" (secondary, jumps to the Playground).
- Proof line: "Six workflow rules, a secret-signature scan and SHA-256 artifact verification run on every push."

## Components

Tokens below are written against the dark theme; the light theme uses the same names under `colors.light`, so implement components with semantic CSS variables (`--pg-panel`, `--pg-text`) that the theme switch re-points. Borders are 1px `line` (inputs use `line-strong`) and are specified in prose because the token schema has no border property.

```yaml
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    typography: "{typography.label-lg}"
    rounded: "{rounded.md}"
    height: 40px
    padding: 16px
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
    textColor: "{colors.on-primary}"
  button-secondary:
    backgroundColor: "{colors.dark.raised}"
    textColor: "{colors.dark.text}"
    typography: "{typography.label-lg}"
    rounded: "{rounded.md}"
    height: 40px
    padding: 16px
  button-danger:
    backgroundColor: "{colors.dark.critical}"
    textColor: "{colors.on-primary}"
    typography: "{typography.label-lg}"
    rounded: "{rounded.md}"
    height: 40px
    padding: 16px
  input-default:
    backgroundColor: "{colors.dark.panel}"
    textColor: "{colors.dark.text}"
    typography: "{typography.body-md}"
    rounded: "{rounded.md}"
    height: 40px
    padding: 12px
  input-error:
    backgroundColor: "{colors.dark.panel}"
    textColor: "{colors.dark.critical}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.md}"
    padding: 12px
  panel:
    backgroundColor: "{colors.dark.panel}"
    textColor: "{colors.dark.text}"
    rounded: "{rounded.lg}"
    padding: 24px
  dialog:
    backgroundColor: "{colors.dark.panel}"
    textColor: "{colors.dark.text}"
    rounded: "{rounded.lg}"
    padding: 24px
  drawer:
    backgroundColor: "{colors.dark.panel}"
    textColor: "{colors.dark.text}"
    rounded: "{rounded.none}"
    padding: 24px
  code-panel:
    backgroundColor: "{colors.dark.canvas}"
    textColor: "{colors.dark.text}"
    typography: "{typography.code-md}"
    rounded: "{rounded.lg}"
    padding: 16px
  code-line-critical:
    backgroundColor: "{colors.dark.critical-tint}"
    textColor: "{colors.dark.text}"
    typography: "{typography.code-md}"
  code-line-high:
    backgroundColor: "{colors.dark.high-tint}"
    textColor: "{colors.dark.text}"
    typography: "{typography.code-md}"
  code-line-medium:
    backgroundColor: "{colors.dark.medium-tint}"
    textColor: "{colors.dark.text}"
    typography: "{typography.code-md}"
  diff-removed:
    backgroundColor: "{colors.dark.critical-tint}"
    textColor: "{colors.dark.text}"
    typography: "{typography.code-md}"
  diff-added:
    backgroundColor: "{colors.dark.pass-tint}"
    textColor: "{colors.dark.text}"
    typography: "{typography.code-md}"
  table-row-hover:
    backgroundColor: "{colors.dark.raised}"
    textColor: "{colors.dark.text}"
    typography: "{typography.data-md}"
    height: 36px
  nav-item-active:
    backgroundColor: "{colors.dark.raised}"
    textColor: "{colors.dark.text}"
    typography: "{typography.label-md}"
    rounded: "{rounded.md}"
    height: 36px
  chip:
    backgroundColor: "{colors.dark.panel}"
    textColor: "{colors.dark.text-muted}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.sm}"
    height: 28px
    padding: 8px
  chip-selected:
    backgroundColor: "{colors.dark.raised}"
    textColor: "{colors.dark.text}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.sm}"
    height: 28px
    padding: 8px
  tab:
    backgroundColor: "{colors.dark.panel}"
    textColor: "{colors.dark.text-muted}"
    typography: "{typography.label-md}"
    height: 40px
    padding: 16px
  tab-active:
    backgroundColor: "{colors.dark.panel}"
    textColor: "{colors.primary}"
    typography: "{typography.label-md}"
    height: 40px
    padding: 16px
  kbd:
    backgroundColor: "{colors.dark.raised}"
    textColor: "{colors.dark.text-muted}"
    typography: "{typography.code-sm}"
    rounded: "{rounded.sm}"
    padding: 4px
  badge-critical:
    backgroundColor: "{colors.dark.critical-tint}"
    textColor: "{colors.dark.critical}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.sm}"
  badge-high:
    backgroundColor: "{colors.dark.high-tint}"
    textColor: "{colors.dark.high}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.sm}"
  badge-medium:
    backgroundColor: "{colors.dark.medium-tint}"
    textColor: "{colors.dark.medium}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.sm}"
  badge-low:
    backgroundColor: "{colors.dark.low-tint}"
    textColor: "{colors.dark.low}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.sm}"
  badge-pass:
    backgroundColor: "{colors.dark.pass-tint}"
    textColor: "{colors.dark.pass}"
    typography: "{typography.label-sm}"
    rounded: "{rounded.sm}"
  seal:
    backgroundColor: "{colors.dark.pass-tint}"
    textColor: "{colors.dark.pass}"
    typography: "{typography.code-sm}"
    rounded: "{rounded.sm}"
    padding: 8px
  tooltip:
    backgroundColor: "{colors.dark.raised}"
    textColor: "{colors.dark.text}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.sm}"
    padding: 8px
  toast:
    backgroundColor: "{colors.dark.raised}"
    textColor: "{colors.dark.text}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.md}"
    padding: 12px
  skeleton:
    backgroundColor: "{colors.dark.raised}"
    textColor: "{colors.dark.text-muted}"
    rounded: "{rounded.sm}"
```

**Behavior rules**

- Buttons: one primary per view. Pressed state moves 1px down. Pending keeps the button width and swaps the label ("Connecting…"). Focus ring is a 2px verdigris outline with 2px offset on every interactive element.
- Badges: icon shape plus text label plus tint. Shapes are distinct: filled diamond critical, triangle high, square medium, circle low, check pass. Shapes are custom 12px SVG, not Lucide.
- Seal: a bordered `sm` rectangle with a check shape, the word "Verified" and a 12-character digest in `code-sm` with a copy button for the full value. It appears only when a real verification passed.
- Tables: sticky header, sortable columns with `aria-sort`, density toggle (28, 36, 44px), row click opens a side drawer with the evidence, `j` and `k` move between rows, `Enter` opens, `Esc` closes.
- Tabs: roving tabindex, arrow keys move and activate, `Home` and `End` jump. The underline is 2px verdigris.
- Chips: toggle buttons with `aria-pressed`; the selected state is `raised` plus a check shape, not colour alone.
- Primitives (dialog, select, tabs, tooltip, popover, command palette) come from an accessible headless library such as Radix, Base UI or React Aria; styling is ours. Do not hand-roll focus traps.
- Icons: Lucide stays, used inline at 16px next to text, 1.5px stroke. No icon-in-coloured-circle feature cards.
- Skeletons match real column widths and shimmer only while loading and motion is allowed.

## Do's and Don'ts

- Do use verdigris only for verified, protected and primary-action states.
- Do encode severity three ways: colour, label, shape.
- Do let the first screen of the dashboard answer "what should I work on next".
- Do keep one primary button per view.
- Do keep all copy in the terminology table above.
- Do render the final state immediately under `prefers-reduced-motion`.
- Do feed the hero demo, Playground, rules catalog and Findings table from one rule engine and one finding schema so they cannot drift.
- Do make every animated moment answer a question: what was found, what changed, what is verified.
- Don't use cyan-to-indigo gradients, gradient text, glow, or glass blur.
- Reserve looping motion for an active request or scan and provide pause controls.
- Don't fade-and-slide every section on scroll or lift every card on hover.
- Don't chop content into identical rounded cards with the same shadow.
- Don't use all-caps eyebrow labels, middle-dot meta strings, or "→" on every link.
- Don't number things that are not a sequence.
- Don't accent a single word in a headline with colour or italic.
- Don't use sparkle icons, chat widgets, or "AI-powered" claims.
- Don't validate a field before the person has left it (format masks excepted).
- Don't use a disabled submit button to hide why a form is invalid.
- Don't ship placeholder names ("Acme Inc"), fake logos, invented numbers or privacy claims the code does not back.

## Brand mark and assets

- **Mark:** a gate. Two vertical posts and a lintel on a 24px grid, with a 4px notch cut into the lintel centre. Posts and lintel use `text`; only the notch is verdigris (it is the "checked" part). One-colour version for favicons and small sizes.
- **Wordmark:** "PipelineGuard" in Inter 600, tight tracking, no tagline lockup.
- **Imagery:** none. The product is the image. Product screenshots are real, in both themes, captured by the Playwright screenshot job rather than by hand.
- **Open Graph image:** a static render of the hero in its final state (flagged lines, findings and seal). Regenerated in CI so it never shows an outdated UI.
- **Favicon:** the gate mark; add a small critical shape badge variant for the browser tab when open critical findings exist (static, not animated).

## Landing page

Present the sample scanner output, mutable-action simulation, Playground, repository-to-audit flow, detection-to-triage flow, rule registry, deployment capabilities and footer in that order. Keep the GitHub link in the footer. The hero has one claim, Connect repository as the primary action, and View sample report as the secondary action.

### Sample scan

Build the sample and fix snapshots with the Python scanner using the checked-in workflow fixtures. Type the generated JSON at its import point. Use the returned rule IDs, file locations, risk score, exit status and gate decision. Label the report Sample scan and distinguish the file SHA-256 from the report evidence SHA-256. The registry owns the rule count and guidance.

### Flow graphs

Use a typed spec with node payloads, directed edges and any mode-specific terminal. Draw rounded orthogonal connectors between actual node bounds. Keep completed edges highlighted and move the packet along each edge with WAAPI. At 768px and below, use the same stages in a vertical timeline.

The source node shows a file tree, parsing shows jobs and steps, detection shows rule chips, scoring shows recorded risk and the amber threshold, recording shows the digest with a copy control, and the final decision shows the gate result. Describe hypothetical runner impact as a simulation. In guard mode the packet stops at the CI gate and downstream activity remains unreached.

Expose Play and Pause, previous and next stage, scrubber ticks, arrow-key selection and Trace a finding. Announce the selection in a polite status region and offer the stage order as a text alternative. Wrap evidence and diffs. Use the shared motion controls for offscreen, hidden-tab and reduced-motion behavior.

### Playground and deployment capabilities

Use editable YAML and the browser rule engine for interactive checks. Use the generated registry to explain the rules supported by the Python scanner. State which integrations run today and which need configuration. Keep FAQ details and the repository CTA next to the footer.

## Forms and interaction

### Connect repository

Replaces the current modal and is reused in the landing call to action and the Playground. Progressive disclosure: one field first, the rest once the repository resolves.

| Field | Behavior |
|---|---|
| Repository URL | First field, autofocus in the dialog. `type="url"`, `inputmode="url"`, `autocapitalize="off"`, `spellcheck="false"`. On paste, parse owner and repo, then resolve it. |
| Pipeline ID | Appears after resolve. Suggested as `pipe-<repo>`, editable. Lowercase letters, digits, hyphens, 3 to 48 characters. Uniqueness checked on blur. |
| Branch | Appears after resolve. A select of detected branches, default branch preselected. No spaces, no `..` if typed manually. |

States of the form:

1. **Idle:** only Repository URL and the primary button "Connect repository" (enabled).
2. **Resolving:** a static line under the field, "Checking acme/api…". A spinner only while the request is in flight.
3. **Resolved:** evidence appears before commitment: "Found 4 workflows in `.github/workflows` on `main`" with the file names in `code-sm` and check shapes. Pipeline ID and Branch appear with suggested values. Nothing is uploaded or changed yet.
4. **Not found or empty:** "No workflows found in `.github/workflows` on `main`. Pick another branch or add a workflow file." The form stays editable.
5. **Submitting:** the button keeps its width and reads "Connecting…"; fields lock; typed values are never lost on failure.
6. **Done:** the dialog closes, the new pipeline card is inserted with a layout animation, a toast says "Repository connected. First scan queued." and focus returns to the control that opened the dialog.

### Rules for every form in the product

- Validate on blur first. Do not show an error while the person is still typing, except for format masks. After a field has shown an error, revalidate on every change so the error clears the moment it is fixed.
- Positive confirmation (a check shape with "Found" or "Available") is allowed for asynchronous checks and for fields that previously had an error. Do not decorate every valid field.
- The submit button stays enabled. On submit with one error, focus that field and show its inline error; no summary. With two or more errors, show an error summary at the top of the form with a link to each field and focus the summary; also keep every inline error.
- Errors sit under the field, say what to change, and are tied to the input with `aria-describedby` and `aria-invalid`. Labels are always visible; placeholders are examples, never labels. Do not put the error inside the label element.
- Pending state keeps the button width and locks the fields. Success returns focus to the opener.
- Failure shows a form-level alert at the top of the form: what failed and what to try. Network failures offer "Try again".
- `Enter` submits, `Esc` closes, and closing a dirty form asks once.
- One Zod schema per form, shared by the client check and the API client, so rules live in one place.
- Use React 19 form actions (`<form action>`, `useActionState`) for pending and error state; they work in a client-only Vite app as well.
- Respect `autocomplete` attributes; never block paste.

### Changing a finding's status

Optimistic update with `useOptimistic`, `row-flash` once, a toast "Marked resolved. Undo" for 6 seconds, and an audit entry written by the API. On failure the row reverts and says why. The status control is a select with the four statuses, keyboard operable, with the same verb in the toast and the audit log.

### Filters

Chips for severity and status, stored in the URL query string so any view can be shared or bookmarked. The empty-result state offers "Clear filters".

### Command palette

`Ctrl+K` or `⌘K`, replaces the search mockup. Groups: Findings, Pipelines, Pages, Actions. Recent items first. Fully keyboard navigable. Use `cmdk` or an equivalent headless implementation. Footer shows the key hints as `kbd`.

## Dashboard patterns

```
┌────────┬─────────────────────────────────────────────────────┐
│Monitor │ Findings                    [Search ⌘K] [Updated 12s]│
│ Overview│ ┌ Needs attention ────────────────┐ ┌ Open now ───┐ │
│ Findings│ │ ◆ PG-WF-00x  pipe-auth   4d     │ │ 3 critical  │ │
│ Incidents│ │ ▲ PG-WF-00y  pipe-web   1d     │ │ ▬▬▬▬▬ bar   │ │
│Guard   │ │ ■ …                              │ │ in 2 pipes  │ │
│ Workflows│ └─────────────────────────────────┘ └─────────────┘ │
│ Secrets │ ┌ Run risk, last 14 days ─────────────────────────┐ │
│ Artifacts│ │ one line, one threshold, labelled endpoints     │ │
│Pipelines│ └─────────────────────────────────────────────────┘ │
│ Pipelines│                                                     │
│ Runs   │                                                      │
│Records │                                                      │
│ Audit log│                                                    │
│Settings│                                                      │
└────────┴─────────────────────────────────────────────────────┘
```

- **Overview first screen:** the ranked "Needs attention" queue, one sentence of posture ("3 critical findings are open across 2 pipelines. Oldest is 4 days."), a single stacked severity bar and one run-risk line chart (only when >= 5 data points exist). At most four plain stats, set as text, not tiles. Ranking is severity first, then age, with no hidden score, so the order can be explained in one sentence. The top item in Needs attention is a featured row that shows the offending line. It is not an accordion; the drawer remains the full evidence view. The primary action on Overview is Open evidence. Connect repository is secondary.
- **First run:** with no pipelines, the Overview is a single panel with the Connect repository form and a short list of what happens next. After connecting, a "First scan" row shows real steps (queued, reading workflows, applying rules, recorded) as static text with check shapes, updating as the API reports them.
- **Navigation:** grouped (Monitor, Guard, Pipelines, Records), sentence-case group labels, collapses to a 56px icon rail, becomes a drawer below 640px. The open-findings count is a number badge, not a pulsing dot. Group and page names match the terminology table.
- **Status line:** "Connected" or "Degraded" as text plus a static dot, with "Updated 12s ago". The manual refresh button spins only while a request is in flight. Polling is 15s, pauses when the tab is hidden, and two consecutive failures flip the status to Degraded.
- **Evidence beside the finding:** the row opens a right drawer with the offending lines (`code-panel` with the flagged range in a severity tint), the rule, the score, a suggested fix as a diff, and the status history. No inline accordion that pushes rows around.
- **Loading:** static skeleton rows that match the column widths. **Error:** panel-level message with "Try again" and the request id.
- **Charts:** Recharts is fine. One series, flat colour from tokens, direct labels instead of legends, one threshold line, no gradient fills, tooltips in `panel` colours. Severity bars use the shape-plus-colour encoding in their labels. Do not draw a line chart with fewer than 5 points. Use the bullet-bar pattern for per-pipeline risk.
- **Density:** the default is 36px rows; the person's choice is remembered.
- **Settings:** the connection test shows the request, the status and the response time as plain rows, not a decorative card.

## Architecture and scalability

Keep React 19, Vite and Tailwind for the dashboard. Change how the code is organised so features can be added without touching each other and so the landing page never pays for dashboard code.

Target layout (pnpm workspaces). Start as one app and extract in the order shown in Build order; the folder boundaries below make that extraction mechanical.

```
pipelineguard/
  apps/
    web/            landing page (Astro with React islands is the recommended
                    target; a lazy route in the Vite app is the starting point)
    dashboard/      Vite + React 19 single-page app
      src/
        app/          router, providers, query client, theme, motion config
        routes/       one lazy route per feature
        features/     findings/ incidents/ workflows/ secrets/ artifacts/
                      pipelines/ runs/ audit/
          <feature>/  api.ts  queries.ts  schemas.ts  components/  index.ts
  packages/
    tokens/         generated tokens.css, tailwind theme, tokens.json
    rules/          pure TypeScript rule engine, finding schema (Zod),
                    sample workflows, one test fixture per rule
    ui/             Button Input Select Badge Panel Table Drawer Dialog Toast
                    EmptyState Skeleton Kbd Seal
    motion/         motion tokens and reduced-motion helpers
  design/           DESIGN.md
```

- **One rule engine:** `packages/rules` is the single source for rule definitions, severities, examples and fixes. The hero demo, Playground, rules catalog, Findings table and backend contract tests all import from it. Each rule has a fixture: input workflow in, expected findings with line numbers out. The demo is a test.
- **Routing:** URL-driven routes with React Router or TanStack Router instead of the custom history manager in `App.jsx`. Code-split every feature route with `lazy()`. Filters and drawer state live in the URL.
- **Server state:** replace the central `useDashboardData` hook with TanStack Query: per-feature queries, background refresh, request deduplication, optimistic mutations with rollback.
- **Single sources of truth:** `severity.ts` maps a severity to token, label and icon shape; Zod schemas define each API type and each form; this file defines every colour, size and duration. Components receive data through props and do not fetch.
- **Tables:** TanStack Table for sort and filter, TanStack Virtual once a list passes a few hundred rows.
- **Tokens:** author here, then generate. Export a Tailwind theme and DTCG tokens from this file with the `@google/design.md` CLI (run `npx @google/design.md export --help` for the format names in your installed version; they have changed across alpha releases), and generate `tokens.css` from that. Map `colors.light.*` and `colors.dark.*` to semantic variables under the theme selectors. Never write a hex value in a component.
- **TypeScript:** adopt it feature by feature; the prop contracts in the current docs are already written as interfaces.
- **Animation code:** dashboard uses Motion with `LazyMotion` and `domMax` loaded only for layout animation (`m` components, `strict` mode so a stray full `motion` import fails loudly). Landing uses CSS and WAAPI. A shared `motion.ts` exposes the tokens above, so no component hard-codes a duration. Add GSAP only if a scrubbed, pinned scroll sequence is later needed.
- **Marketing site separation:** the landing page is public, indexable and performance-critical, so it should not ship the dashboard router, query client or chart library. Astro with React islands (hero demo, Playground, tabs, connect form) gives static HTML for everything else and imports the same `tokens`, `rules` and `ui` packages. Until then, keep it a lazy route that imports nothing from `features/`.
- **Contracts:** the backend publishes an OpenAPI document; generate the API client types from it and validate responses with the Zod schemas in dev builds.
- **Budgets:** landing route LCP 2.5s or better, INP 200ms or better, CLS 0.1 or better. Initial landing JavaScript target 80 KB gzipped or less, with the Playground, charts and any Motion bundle loaded on demand. Fonts under 60 KB total. The dashboard bundle stays out of the landing route.

## Quality gates

- `npx @google/design.md lint DESIGN.md` and `diff` in CI to catch token regressions and contrast failures.
- Rule engine fixtures run in CI; a changed rule that alters the hero sample's findings fails the build until the copy is updated.
- Automated accessibility checks with axe in Playwright for landing, a form error state, the findings table and the open drawer.
- Visible keyboard focus, a full keyboard path through every form and table, targets at least 24px (aim for 40px), text resizable to 200%, `forced-colors` and `prefers-contrast` spot checks.
- Playwright screenshots for the hero (broken and fixed states) in both themes and at 360px, to catch token drift.
- Reduced-motion run of the whole landing page; hero must show the final state with no travel.
- Audit Chromium, Firefox 159+ and WebKit at 390, 768, 1024 and 1440 px in both themes and motion preferences. Check axe, external requests, and visible content. Capture keyboard and screen-reader states plus severity shapes under emulated color vision deficiencies.
- Measure the production landing page on mobile and desktop. Require Lighthouse performance of at least 90 and accessibility of 100, CLS below 0.05, and no animation task over 100 ms at 4x CPU throttling.
- Copy review against the terminology table before each release, plus a simple lint that fails on banned strings ("AI-powered", "Submit", exclamation marks in UI copy).

## Build order

1. Tokens: generate `tokens.css` and the Tailwind theme from this file; set up fonts and the theme toggle.
2. Rules package: finding schema, six rules, fixtures, sample workflows. Everything visible depends on it.
3. Shared UI: Button, Input, Badge, Panel, Table, Dialog, Drawer, Toast, Skeleton, EmptyState, Seal.
4. Shell: router, sidebar, navbar with static status, command palette.
5. Findings: queue, table, drawer, status change with undo. This proves the patterns.
6. Connect repository form and pipelines grid (three-field version first, resolve step second).
7. Landing: hero scan with fix and seal first, then Playground, incident tabs, rules catalog, how it works, FAQ, final form.
8. Remaining pages (runs, audit log, workflows, secrets, artifacts, settings).
9. Quality gates in CI; split the landing page into its own app if search visibility or bundle size calls for it.

## Sources

Studied while preparing this file. Patterns were adapted, not copied. Pages named as references were read for patterns, not reproduced.

- DESIGN.md format specification (Google Labs), used to validate section order, token schema, grouped light and dark colours, motion tokens and the `@google/design.md` CLI: https://github.com/google-labs-code/design.md
- web.dev, "New to the web platform in October" (2026-10-29): scroll-driven animations reach Baseline newly available (Chrome 115, Safari 26, Firefox 159): https://web.dev/blog/web-platform-10-2026
- Motion documentation on reducing bundle size (`LazyMotion`, `domAnimation` versus `domMax` for layout animation): https://motion.dev/motion/guide-reduce-bundle-size/
- Evil Martians, study of 100+ developer-tool landing pages: https://evilmartians.com/chronicles/we-studied-100-devtool-landing-pages-here-is-what-actually-works-in-2025
- Department of Product, 2026 homepage UX review (Linear's embedded product demo that works without signing up): https://departmentofproduct.substack.com/p/deep-homepage-ux-explored
- Line25, landing page examples 2026 (Vercel's live deployment view, code-centric developer pages): https://line25.com/articles/best-landing-page-design-examples-2026/
- Webstacks, Semgrep case study (interactive demos and a rule playground as product surfaces): https://www.webstacks.com/client-stories/semgrep
- Baymard Institute, inline form validation (avoid premature validation, clear errors on correction, positive inline validation): https://baymard.com/research-articles/inline-form-validation
- Nielsen Norman Group, form error guidelines (a summary should not be the only error signal): https://www.nngroup.com/articles/errors-forms-design-guidelines/
- Australian Government Department of Agriculture design system, accessible form validation (one error: focus the field, no summary): https://design-system.agriculture.gov.au/patterns/accessible-form-validation-and-recovery
- CMS Design System, error validation pattern (summary below the page heading, inline messages repeated): https://design.cms.gov/patterns/Forms/error-validation/

Carried over from v1 and not re-checked in this pass:

- StepSecurity, CI/CD supply-chain product pages (story anchored on real attacks, one surface per attack stage): https://www.stepsecurity.io/platform
- Fuselab, security dashboard design (density is fine, idle motion is costly, encode severity twice): https://fuselabcreative.com/cybersecurity-dashboard-design/
- OpenReplay, Motion versus GSAP: https://blog.openreplay.com/motion-vs-gsap/
- Developer-docs font notes: https://fontalternatives.com/blog/best-fonts-developer-docs-api-reference/
- Gallery for security pages: https://www.saasframe.io/landing-page-examples/cybersecurity-threat-detection

What was taken from each reference:

| Reference | Taken | Left out |
|---|---|---|
| Linear, Vercel, Evervault | A working product surface in the hero; typography and product as the identity | Cinematic gradients, 3D visuals, dark atmospheric glow |
| Resend | Type as the differentiator; code on the page | Decorative serif display |
| Semgrep | A playground that runs real rules on pasted input | Scrolling logo bars, ROI calculator |
| StepSecurity | Story told through real attacks, one surface per stage | Vendor-style stat tiles |
| Government design systems | Error summary rules, focus management, plain error language | Visual styling |