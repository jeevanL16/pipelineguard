import fs from "node:fs";
import path from "node:path";

const DIST_ASSETS = path.resolve(import.meta.dirname, "../dist/assets");
if (!fs.existsSync(DIST_ASSETS)) {
  throw new Error(`Build assets directory missing: ${DIST_ASSETS}. Run 'npm run build' first.`);
}

const files = fs.readdirSync(DIST_ASSETS).filter((f) => f.endsWith(".js"));
const appChunks = files.filter((f) =>
  /^(DashboardShell|DashboardRoutes|OverviewPage|FindingsPage|IncidentsPage|SecretsPage|PipelinesPage|RunsPage|AuditLogPage|ArtifactsPage|FindingsTable|FindingDrawer|FeaturedFindingCard|ConnectRepositoryForm|ConnectRepositoryDialog)-/.test(
    f
  )
);

if (appChunks.length < 10) {
  throw new Error(`Expected >= 10 /app chunks, found ${appChunks.length}: ${appChunks.join(", ")}`);
}

const FORBIDDEN_MARKERS = [
  "AKIAIOSFODNN7EXAMPLE",
  "lint-title.sh",
  "actions/setup-node@v4",
  "my-org/payments-api",
  "HERO_BROKEN_WORKFLOW",
  "PLAYGROUND_SAMPLES",
  "Verify build",
  JSON.parse(fs.readFileSync(new URL("../src/generated/sampleScan.json", import.meta.url), "utf8")).before.evidenceDigest,
];

const sampleChunk = files.find((file) => file.startsWith("sampleData-"));
const playgroundChunk = files.find((file) => file.startsWith("LandingSections-"));
if (!sampleChunk || !playgroundChunk) throw new Error("Expected separate generated sample and landing sections chunks");

const contents = new Map(files.map((file) => [file, fs.readFileSync(path.join(DIST_ASSETS, file), "utf8")]));
if (!contents.get(sampleChunk).includes(FORBIDDEN_MARKERS.at(-1)) || !contents.get(playgroundChunk).includes("lint-title.sh")) {
  throw new Error("Bundle isolation markers are missing from their landing chunks");
}

const accessibleFromApp = new Set(appChunks);
const violations = [];
for (const chunkName of accessibleFromApp) {
  const code = contents.get(chunkName);
  for (const match of code.matchAll(/(?:\bfrom\s*|\bimport\s*)["']\.\/([^"']+\.js)["']/g)) {
    if (contents.has(match[1])) accessibleFromApp.add(match[1]);
  }
  for (const marker of FORBIDDEN_MARKERS) {
    if (code.includes(marker)) violations.push({ chunk: chunkName, marker });
  }
  if (chunkName.startsWith("index-")) continue;
  for (const landingChunk of [sampleChunk, playgroundChunk]) {
    if (code.includes(landingChunk)) violations.push({ chunk: chunkName, marker: `loads ${landingChunk}` });
  }
}

if (violations.length > 0) {
  throw new Error(`R8 bundle isolation failed: ${JSON.stringify(violations, null, 2)}`);
}

console.log(
  JSON.stringify(
    {
      bundleIsolationR8: "PASSED",
      checkedAppChunks: accessibleFromApp.size,
      isolatedLandingSampleChunk: sampleChunk,
      isolatedPlaygroundChunk: playgroundChunk,
    },
    null,
    2
  )
);
