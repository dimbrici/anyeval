import { existsSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

const REPO_NODE_MODULES = join(import.meta.dirname, "..", "..", "node_modules");

/**
 * Path to pi's own jiti loader, which is how pi loads TypeScript extension entries.
 *
 * Resolution order:
 *   1. `JITI_STATIC`, for CI or a machine where pi lives somewhere unusual;
 *   2. the pi installed as a devDependency of this repo (its own nested jiti, else the
 *      hoisted one in the repo's node_modules);
 *   3. the standard pi install under the user's home.
 *
 * The caller imports the returned path and treats a failure as an unverified load, so a
 * machine without pi reports `UNVERIFIED` rather than failing the test file at import
 * time.
 */
export function jitiStaticPath(): string {
  if (process.env.JITI_STATIC) return process.env.JITI_STATIC;
  const local = [
    join(REPO_NODE_MODULES, "@earendil-works", "pi-coding-agent", "node_modules", "jiti", "lib", "jiti-static.mjs"),
    join(REPO_NODE_MODULES, "jiti", "lib", "jiti-static.mjs"),
  ].find(existsSync);
  if (local) return local;
  return join(
    homedir(),
    ".local",
    "lib",
    "node_modules",
    "@earendil-works",
    "pi-coding-agent",
    "node_modules",
    "jiti",
    "lib",
    "jiti-static.mjs",
  );
}
