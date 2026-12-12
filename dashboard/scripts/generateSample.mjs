import { spawnSync } from "node:child_process";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "../..");
const [python, ...flags] = process.env.PG_BUILD_PYTHON
  ? [process.env.PG_BUILD_PYTHON]
  : process.platform === "win32" ? ["py", "-3.11"] : ["python3"];
const result = spawnSync(python, [...flags, "-m", "dashboard.scripts.generate_sample"], {
  cwd: root, stdio: "inherit",
});
if (result.error) console.error(result.error.message);
process.exitCode = result.status ?? 1;
