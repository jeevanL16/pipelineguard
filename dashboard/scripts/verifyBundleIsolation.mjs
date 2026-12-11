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
];

const violations = [];
for (const chunkName of appChunks) {
  const code = fs.readFileSync(path.join(DIST_ASSETS, chunkName), "utf8");
  for (const marker of FORBIDDEN_MARKERS) {
    if (code.includes(marker)) {
      violations.push({ chunk: chunkName, marker });
    }
  }
  if (/sampleWorkflows-/.test(code)) {
    violations.push({ chunk: chunkName, marker: "imports sampleWorkflows chunk" });
  }
}

const landingSamplesChunk = files.find((f) => f.startsWith("sampleWorkflows-"));
if (!landingSamplesChunk) {
  throw new Error("Expected dedicated landing-only sampleWorkflows-*.js chunk cleanly separated from /app.");
}

if (violations.length > 0) {
  throw new Error(`R8 bundle isolation failed: ${JSON.stringify(violations, null, 2)}`);
}

console.log(
  JSON.stringify(
    {
      bundleIsolationR8: "PASSED",
      checkedAppChunks: appChunks.length,
      isolatedLandingSampleChunk: landingSamplesChunk,
    },
    null,
    2
  )
);
