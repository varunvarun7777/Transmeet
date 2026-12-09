// npm run dev    start Transmeet (Transmeet.bat server) and open it in the browser once it is ready
// npm start      start it without opening a browser
// npm run open   just open the browser (the app must already be running)
// --wait-open    wait for a copy that is starting elsewhere (the VS Code task), then open the browser
// If Transmeet is already running (e.g. from VS Code), dev/start only open the page, so two
// copies never fight over port 8000. Ctrl+C stops the copy this command started.
"use strict";
const { spawn } = require("child_process");
const http = require("http");
const path = require("path");

const URL = "http://localhost:8000";
const args = new Set(process.argv.slice(2));

const health = () => new Promise((resolve) => {
  const req = http.get(`${URL}/api/health`, { timeout: 2000 }, (res) => {
    let body = "";
    res.on("data", (c) => { body += c; });
    res.on("end", () => { try { resolve(JSON.parse(body)); } catch { resolve(null); } });
  });
  req.on("error", () => resolve(null));
  req.on("timeout", () => { req.destroy(); resolve(null); });
});

const openBrowser = () => {
  console.log(`\n  Transmeet is ready: ${URL}\n`);
  if (!args.has("--no-open")) spawn("cmd.exe", ["/c", "start", "", URL], { detached: true, stdio: "ignore" }).unref();
};

async function waitUntilReady() {
  // the translator loads last, so wait for it before showing the page
  for (;;) {
    const h = await health();
    if (h?.translator) return;
    await new Promise((r) => setTimeout(r, 2000));
  }
}

(async () => {
  if (args.has("--wait-open")) {
    await waitUntilReady();
    return openBrowser();
  }
  if (await health()) {
    if (!args.has("--open-only")) console.log("Transmeet is already running; not starting a second copy.");
    await waitUntilReady();
    return openBrowser();
  }
  if (args.has("--open-only")) {
    console.error(`Transmeet is not running. Start it with "npm run dev".`);
    process.exit(1);
  }
  console.log("Starting Transmeet (loading the models takes about a minute)...");
  const bat = path.join(__dirname, "..", "Transmeet.bat");
  const app = spawn("cmd.exe", ["/d", "/c", bat, "server"], { stdio: "inherit" });
  app.on("exit", (code) => process.exit(code ?? 0));
  process.on("SIGINT", () => app.kill("SIGINT"));
  await waitUntilReady();
  openBrowser();
})();
