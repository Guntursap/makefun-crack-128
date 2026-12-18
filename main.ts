// Entry point shim: the real solver is main.py (pure Python, per brief).
// This spawns it with inherited stdio/env and mirrors its exit code.
import { spawn } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const child = spawn("python3", [join(here, "main.py")], {
  stdio: "inherit",
  env: process.env,
});

child.on("error", (err) => {
  console.error(`failed to spawn python3 main.py: ${err.message}`);
  process.exit(1);
});

child.on("close", (code, signal) => {
  if (signal) {
    process.kill(process.pid, signal);
  } else {
    process.exit(code ?? 1);
  }
});
