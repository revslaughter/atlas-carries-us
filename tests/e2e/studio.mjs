// End-to-end test of `acu studio`. It copies the Go adapter's invented
// fixture into a work folder, starts the studio there, and checks the API's
// guards and the session token. Then it opens the printed address, which
// holds the token, and drives the page in Chromium as a person would: pick the
// folder, write the proposed atlas.yaml, extract, record two tour steps,
// reorder them by keyboard, save, suggest regions, mark one as checked,
// change the description, run the adapters again, and see a save over a
// newer file refused. It checks atlas.yaml after each save and fails on any
// console error. It also writes screenshots of the setup screen and the
// editor in both themes. Last, it opens a second project, Go with a Rust
// crate whose build script leaves a mark, in restricted mode: the map's help
// names the skipped Rust entry, and neither the open nor a second
// extraction runs the build script.
//
//   node tests/e2e/studio.mjs <acu program> <work folder>
//
// The fixture needs the Go adapter (acu-adapter-go on the PATH, or the
// source in this repository). The exit code is 1 when a check fails.

import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { request } from "node:http";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const acu = resolve(process.argv[2] ?? join(repo, "target/release/acu"));
const work = resolve(process.argv[3] ?? join(repo, "out/studio"));
const port = 4391;
const base = `http://127.0.0.1:${port}/`;
const failures = [];
const check = (ok, what, detail = "") => {
  if (!ok) failures.push(`${what}${detail ? "\n    " + String(detail).replace(/\n/g, "\n    ") : ""}`);
};

rmSync(work, { recursive: true, force: true });
const code = join(work, "code");
const project = join(code, "lending");
mkdirSync(code, { recursive: true });
cpSync(join(repo, "adapters/go/testdata/fixture"), project, { recursive: true });
const configPath = join(project, "atlas.yaml");
const yaml = () => readFileSync(configPath, "utf8");

// The project for restricted mode: the Go fixture, and a Rust crate whose
// build script writes a mark beside it when anything builds the crate.
const mixed = join(code, "mixed");
cpSync(join(repo, "adapters/go/testdata/fixture"), mixed, { recursive: true });
const buildMark = join(mixed, "build-script-ran");
mkdirSync(join(mixed, "core/src"), { recursive: true });
writeFileSync(join(mixed, "core/Cargo.toml"), '[package]\nname = "core"\nversion = "0.1.0"\nedition = "2021"\n');
writeFileSync(
  join(mixed, "core/src/lib.rs"),
  "//! An invented crate.\n\n/// Adds one.\npub fn one(x: u32) -> u32 {\n    x + 1\n}\n",
);
writeFileSync(
  join(mixed, "core/build.rs"),
  'fn main() {\n    std::fs::write(concat!(env!("CARGO_MANIFEST_DIR"), "/../build-script-ran"), "ran").unwrap();\n}\n',
);
const mixedConfig = [
  "version: 1",
  "project:",
  "  name: Mixed",
  "languages:",
  "  - adapter: go",
  "  - adapter: rust",
  "    root: core",
  "",
].join("\n");

/** Sends one raw HTTP request, so the test can set any Host or Origin. */
function raw(method, path, headers = {}, body = "") {
  return new Promise((ok, fail) => {
    const req = request({ host: "127.0.0.1", port, method, path, headers }, res => {
      let data = "";
      res.on("data", d => (data += d));
      res.on("end", () => ok({ status: res.statusCode, headers: res.headers, body: data }));
    });
    req.on("error", fail);
    req.end(body);
  });
}

/** The session token from the address that acu printed; set at start. */
let token = "";
/** The headers of a call from the studio's own page, with its session value; set at start. */
let own = {};

/** Waits up to three minutes for the last job to end, and returns it. */
async function waitForJob() {
  for (let i = 0; i < 1800; i++) {
    const r = await raw("GET", "/api/job", own);
    const job = r.status === 200 ? JSON.parse(r.body).job : null;
    if (job && job.state !== "running") return job;
    await new Promise(ok => setTimeout(ok, 100));
  }
  return null;
}

const child = spawn(acu, ["studio", "--addr", `127.0.0.1:${port}`, "--root", code, "--workspace", join(work, "ws")], {
  stdio: ["ignore", "ignore", "pipe"],
});
let serverLog = "";
child.stderr.on("data", d => (serverLog += d));
const stop = () => child.kill();
process.on("exit", stop);

async function main() {
  // Wait for both start lines in full; standard error arrives in pieces.
  const startRe = /\?token=([0-9a-f]{64}) [^\n]*\n[^\n]*Authorization: Bearer ([0-9a-f]{64})[^\n]*\n/;
  for (let i = 0; i < 300 && !startRe.test(serverLog); i++) await new Promise(r => setTimeout(r, 100));
  check(serverLog.includes("serving the studio"), "acu studio starts", serverLog);
  const lines = serverLog.match(startRe);
  token = lines?.[1] ?? "";
  check(token !== "", "acu prints the address with a 64-digit token", serverLog);
  check(lines?.[2] === token, "acu prints the header for MCP clients", serverLog);

  // The session token: the exchange first, for a one-time code, then the
  // trade of the code for the session value. acu sets no cookie (#50).
  const host = { Host: `127.0.0.1:${port}` };
  const wrongExchange = await raw("GET", "/?token=nope", host);
  check(
    wrongExchange.status === 401 && !wrongExchange.headers.location && !wrongExchange.headers["set-cookie"],
    "a wrong token in the address gets no code",
    wrongExchange.status,
  );
  const exchange = await raw("GET", `/?token=${token}`, host);
  const codeMatch = /^\/#acu=([0-9a-f]{64})$/.exec(exchange.headers.location ?? "");
  check(
    exchange.status === 303 && !!codeMatch && !exchange.headers["set-cookie"],
    "the token in the address becomes a one-time code in the fragment, and no cookie",
    JSON.stringify(exchange.headers),
  );
  const trade = {
    Host: `127.0.0.1:${port}`,
    Origin: `http://127.0.0.1:${port}`,
    "Content-Type": "application/json",
    "X-Acu-Studio": "1",
  };
  const codeBody = JSON.stringify({ code: codeMatch?.[1] ?? "" });
  const otherPortTrade = await raw("POST", "/api/session", { ...trade, Origin: "http://127.0.0.1:3000" }, codeBody);
  check(otherPortTrade.status === 403, "a page on another local port cannot trade a code", otherPortTrade.status);
  const traded = await raw("POST", "/api/session", trade, codeBody);
  const session = traded.status === 200 ? JSON.parse(traded.body).session : "";
  check(/^[0-9a-f]{64}$/.test(session), "the code trades for a session value", traded.body);
  check(session !== token, "the session value differs from the token");
  const again = await raw("POST", "/api/session", trade, codeBody);
  check(again.status === 401, "a code trades only once", again.status);
  own = { ...trade, "X-Acu-Session": session };
  const noToken = await raw("GET", "/api/state", host);
  check(
    noToken.status === 401 && /token/.test(JSON.parse(noToken.body).error),
    "a call without the token is refused",
    noToken.body,
  );
  const noTokenPost = await raw("POST", "/api/folders", { ...own, "X-Acu-Session": "" }, "{}");
  check(noTokenPost.status === 401, "a changing call without the token is refused", noTokenPost.status);
  const tokenAsSession = await raw("GET", "/api/state", { ...host, "X-Acu-Session": token });
  check(tokenAsSession.status === 401, "the token itself in the session header is refused", tokenAsSession.status);
  const oldCookie = await raw("GET", "/api/state", { ...host, Cookie: `acu-token-${port}=${session}` });
  check(oldCookie.status === 401, "a cookie opens nothing, whatever it holds", oldCookie.status);
  const withSession = await raw("GET", "/api/state", { ...host, "X-Acu-Session": session });
  check(withSession.status === 200, "the session value reaches the API", withSession.status);
  const bearer = await raw("GET", "/api/state", { ...host, Authorization: `Bearer ${token}` });
  check(bearer.status === 200, "a bearer token reaches the API", bearer.status);
  const noTokenData = await raw("GET", "/data/atlas.json", host);
  check(noTokenData.status === 401, "the studio's data needs the token", noTokenData.status);
  const mcpHeaders = { ...host, "Content-Type": "application/json", Accept: "application/json, text/event-stream" };
  const noTokenMcp = await raw("POST", "/mcp", mcpHeaders, "{}");
  check(noTokenMcp.status === 401, "MCP without the token is refused", noTokenMcp.status);
  check(
    noTokenMcp.headers["www-authenticate"] === 'Bearer realm="acu"',
    "MCP names the bearer scheme",
    noTokenMcp.headers["www-authenticate"],
  );
  const sessionMcp = await raw("POST", "/mcp", { ...mcpHeaders, "X-Acu-Session": session }, "{}");
  check(sessionMcp.status === 401, "the session value alone does not open MCP", sessionMcp.status);
  const foreignMcp = await raw("POST", "/mcp", { ...mcpHeaders, Origin: "http://evil.example" }, "{}");
  check(
    foreignMcp.status === 403 && !foreignMcp.headers["www-authenticate"],
    "MCP refuses another site with 403 before the token",
    foreignMcp.status,
  );

  // The guards.
  const st = await raw("GET", "/api/state", own);
  check(st.status === 200 && JSON.parse(st.body).setup === true, "GET /api/state answers", st.body);
  check(st.headers["x-content-type-options"] === "nosniff", "answers send nosniff");
  const evilHost = await raw("GET", "/api/state", { ...own, Host: "evil.example" });
  check(evilHost.status === 403, "a foreign Host is refused", evilHost.status);
  const evilOrigin = await raw("POST", "/api/folders", { ...own, Origin: "http://evil.example" }, "{}");
  check(evilOrigin.status === 403, "a foreign Origin is refused", evilOrigin.status);
  const noGuard = await raw("POST", "/api/folders", { ...own, "X-Acu-Studio": "" }, "{}");
  check(noGuard.status === 403, "a call without the guard header is refused", noGuard.status);
  const crossSite = await raw("POST", "/api/folders", { ...own, "Sec-Fetch-Site": "cross-site" }, "{}");
  check(crossSite.status === 403, "a cross-site call is refused", crossSite.status);
  const textBody = await raw("POST", "/api/folders", { ...own, "Content-Type": "text/plain" }, "{}");
  check(textBody.status === 415, "a call without a JSON body is refused", textBody.status);
  const preflight = await raw("OPTIONS", "/api/folders", { Host: own.Host, Origin: "http://evil.example" });
  check(
    preflight.status === 403 && !preflight.headers["access-control-allow-origin"],
    "a preflight gets no CORS grant",
  );
  const outside = await raw("POST", "/api/folders", own, JSON.stringify({ path: "/" }));
  check(outside.status === 403, "the picker refuses a folder outside its root", outside.body);
  const badClone = await raw("POST", "/api/clone", own, JSON.stringify({ url: "ext::sh -c touch% /tmp/x" }));
  check(badClone.status === 400, "a clone of a non-HTTPS address is refused", badClone.body);
  const noTrust = await raw("POST", "/api/open", own, JSON.stringify({ path: project, config: "version: 1\n" }));
  check(noTrust.status === 428, "opening without trust is refused", noTrust.body);

  const browser = await chromium.launch();
  const errors = [];
  // One context, so that a second tab shares the page's local storage.
  const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, colorScheme: "dark" });
  const page = await context.newPage();
  page.on("pageerror", e => errors.push("page error: " + e.message));
  // The stale save below answers 409 on purpose; the browser logs that one.
  page.on(
    "console",
    m => m.type() === "error" && !/status of 409/.test(m.text()) && errors.push("console: " + m.text()),
  );

  // Without the token, the page calls no API and says what to do. The one
  // refused request: the data, with 401. The page still carries the API
  // mark, since a page request never carries the session value.
  const firstVisit = [];
  const onAnswer = r => firstVisit.push(`${r.status()} ${new URL(r.url()).pathname}`);
  page.on("response", onAnswer);
  const logged = page.waitForEvent("console", m => /status of 401/.test(m.text()));
  await page.goto(base);
  await logged;
  await page.waitForFunction(() => /session token/.test(document.getElementById("loading")?.textContent ?? ""));
  page.off("response", onAnswer);
  check(!firstVisit.some(a => a.includes("/api/")), "without the token, the page calls no API", firstVisit.join("\n"));
  check(
    firstVisit.filter(a => a.startsWith("401")).join() === "401 /data/atlas.json",
    "without the token, only the data answers 401",
    firstVisit.join("\n"),
  );
  check((await page.getAttribute('meta[name="acu-api"]', "content")) === "1", "the studio's page carries the API mark");
  check(
    (await page.evaluate(() => localStorage.getItem("acu-session"))) === null,
    "without the token, no session waits",
  );
  check(await page.isHidden("#setup"), "without the token, the setup screen stays shut");
  // The browser logged the data's 401 (awaited above); drop that one line,
  // keep any other.
  const refusedLog = errors.findIndex(e => /status of 401/.test(e));
  if (refusedLog >= 0) errors.splice(refusedLog, 1);

  // Set up the project from the printed address.
  await page.goto(`${base}?token=${token}`);
  check(page.url() === base, "the redirect and the trade drop the token and the code from the address bar", page.url());
  await page.waitForSelector("#setup:not([hidden]) .su-folder");
  const stored = await page.evaluate(() => localStorage.getItem("acu-session"));
  check(/^[0-9a-f]{64}$/.test(stored ?? "") && stored !== token, "the page keeps the session value", stored);
  const cookies = await context.cookies();
  check(cookies.length === 0, "the browser holds no cookie of acu", JSON.stringify(cookies));
  // A second tab of the same address needs no new token.
  const tab = await context.newPage();
  await tab.goto(base);
  await tab.waitForSelector("#setup:not([hidden]) .su-folder");
  await tab.close();
  await page.screenshot({ path: join(work, "shot-setup.png") });
  await page.click(".su-folder:has-text('lending')");
  await page.click("[data-act='choose']");
  await page.waitForSelector("#suText");
  const proposal = await page.inputValue("#suText");
  check(/- adapter: go/.test(proposal), "the proposal names the Go adapter", proposal);
  check(/- plugin: go-chi/.test(proposal), "the proposal finds the chi plugin", proposal);
  check(await page.isDisabled("[data-act='go']"), "extraction waits for trust");
  await page.check("#suTrust");
  await page.screenshot({ path: join(work, "shot-setup-proposal.png") });
  await Promise.all([page.waitForURL(/.*/, { waitUntil: "load" }), page.click("[data-act='go']")]);
  await page.waitForSelector("#editBtn:not([hidden])", { timeout: 180000 });
  check(yaml().startsWith("# atlas.yaml"), "the studio wrote atlas.yaml", yaml());

  // Record two steps, then put the second first by keyboard.
  await page.click("#editBtn");
  await page.waitForSelector("#editor:not([hidden]) [data-act='record']");
  const unit = await page.evaluate(() => {
    const ids = [...window.atlas.model.units.keys()].sort();
    const id = ids.find(i => i.includes("store")) ?? ids[0];
    window.atlas.go({ v: "unit", id });
    return id;
  });
  await page.click("[data-act='record']");
  const hint = await page.getAttribute("input[data-field='title']", "placeholder");
  check(
    !!hint && (await page.inputValue("input[data-field='title']")) === "",
    "a recorded step leaves its title to the person",
    hint,
  );
  await page.fill("input[data-field='title']", "The store");
  await page.fill("textarea[data-field='text']", "The store keeps the `Loan` records.");
  await page.evaluate(() => window.atlas.go({ v: "overview" }));
  await page.click("[data-act='toggle']");
  await page.click("[data-act='record']");
  await page.fill("input[data-field='title']:last-of-type", "Start here");
  const texts = page.locator("textarea[data-field='text']");
  await texts.last().fill("The overview shows each region.");
  const heads = page.locator(".ed-head");
  check((await heads.count()) === 2, "two steps show", await heads.count());
  await heads.nth(1).focus();
  await page.keyboard.press("Alt+ArrowUp");
  const first = await page.locator(".ed-head").first().innerText();
  check(first.includes("Start here"), "Alt+ArrowUp moves the step up", first);
  await page.screenshot({ path: join(work, "shot-editor-tour.png") });
  await Promise.all([page.waitForEvent("load"), page.click("[data-act='save']")]);
  await page.waitForSelector("#editor:not([hidden]) .ed-head");
  let y = yaml();
  check(
    /tour:\n {2}- title: "?Start here"?\n {4}open: \{ view: overview \}/.test(y),
    "the tour starts with the overview step",
    y,
  );
  check(y.includes(`id: "${unit}"`) || y.includes(`id: ${unit}`), "the second step opens the unit by ID", y);
  check(!/drafted/.test(y.split("tour:")[1] ?? ""), "steps that a person wrote carry no drafted mark", y);
  const tourBtn = await page.isVisible("#tourBtn");
  check(tourBtn, "the Tour button shows after the save");

  // Suggest regions, then check one and rename it.
  await page.click("[data-tab='regions']");
  await page.click("[data-act='suggest']");
  await page.waitForSelector(".ed-head");
  await Promise.all([page.waitForEvent("load"), page.click("[data-act='save']")]);
  await page.waitForSelector("#editor:not([hidden]) [data-tab='regions'][aria-selected='true']");
  y = yaml();
  check(/regions:\n/.test(y) && y.includes('drafted: { by: "acu studio"'), "suggested regions carry a drafted mark", y);
  await page.locator("[data-act='toggle']").first().click();
  await page.waitForSelector(".ed-form [data-field='paths']");
  await page.waitForFunction(() => /match \d+ unit/.test(document.querySelector("[data-match]")?.textContent ?? ""));
  await page.click("[data-act='checked-region']");
  await page.fill(".ed-form input[data-field='name']", "Commands");
  await page.screenshot({ path: join(work, "shot-editor-regions.png") });
  await Promise.all([page.waitForEvent("load"), page.click("[data-act='save']")]);
  await page.waitForSelector("#editor:not([hidden]) .ed-head");
  y = yaml();
  const firstRegion = y.split("regions:\n")[1].split("\n  - ")[0];
  check(
    firstRegion.includes("Commands") && !firstRegion.includes("drafted"),
    "the checked region lost its mark",
    firstRegion,
  );

  // The description.
  await page.click("[data-tab='project']");
  await page.fill("[data-field='pdesc']", "A lending service. It lends books to members.");
  await Promise.all([page.waitForEvent("load"), page.click("[data-act='save']")]);
  await page.waitForSelector("#editor:not([hidden]) [data-field='pdesc']");
  y = yaml();
  check(y.includes("A lending service."), "the description saved", y);

  // A save over a newer file fails and says why.
  writeFileSync(configPath, yaml() + "# A person edited this file meanwhile.\n");
  await page.fill("[data-field='pname']", "Lending, renamed");
  await page.click("[data-act='save']");
  await page.waitForSelector(".ed-msg.bad");
  const msg = await page.innerText(".ed-msg.bad");
  check(msg.includes("changed on disk"), "a stale save is refused", msg);
  check(yaml().endsWith("# A person edited this file meanwhile.\n"), "the stale save wrote nothing");
  await page.click("[data-act='discard']");

  // Run the adapters again.
  await page.click("[data-tab='extract']");
  await Promise.all([page.waitForEvent("load", { timeout: 180000 }), page.click("[data-act='extract']")]);
  await page.waitForSelector("#editor:not([hidden]) [data-tab='extract'][aria-selected='true']");

  // Screenshots in the light theme.
  await page.evaluate(() => (document.documentElement.dataset.theme = "light"));
  await page.click("[data-tab='tour']");
  await page.locator("[data-act='toggle']").first().click();
  await page.screenshot({ path: join(work, "shot-editor-tour-light.png") });
  await page.goto(base);
  await page.click("#projectsBtn");
  await page.waitForSelector("#setup:not([hidden]) .su-folder");
  await page.evaluate(() => (document.documentElement.dataset.theme = "light"));
  await page.screenshot({ path: join(work, "shot-setup-light.png") });

  // Restricted mode: open the second project without trust. Its Rust entry
  // stays unread, the map says so, and its build script never runs.
  const before = JSON.parse((await raw("GET", "/api/state", own)).body);
  check(before.restricted === false, "a trusted project runs unrestricted", JSON.stringify(before));
  const opened = await raw(
    "POST",
    "/api/open",
    own,
    JSON.stringify({ path: mixed, config: mixedConfig, restricted: true }),
  );
  check(opened.status === 202, "the open call takes restricted: true in place of trust", opened.body);
  let job = await waitForJob();
  check(job?.state === "done", "the restricted open succeeds", JSON.stringify(job));
  check(
    job?.log?.some(l => /^acu: restricted mode skips the rust entry for core/.test(l)),
    "the job log names the skipped Rust entry",
    (job?.log ?? []).join("\n"),
  );
  const after = JSON.parse((await raw("GET", "/api/state", own)).body);
  check(after.restricted === true, "the studio reports restricted mode", JSON.stringify(after));
  const notesOf = async () => {
    const data = await raw("GET", "/data/atlas.json", own);
    const doc = data.status === 200 ? JSON.parse(data.body) : null;
    return { doc, notes: (doc?.meta?.adapters ?? []).flatMap(a => a.notes ?? []) };
  };
  let seen = await notesOf();
  check(seen.doc?.project?.name === "Mixed", "the restricted project's map shows", seen.doc?.project?.name);
  check(
    (seen.doc?.meta?.adapters ?? []).every(a => a.language !== "rust"),
    "the Rust adapter did not run",
    JSON.stringify(seen.doc?.meta?.adapters),
  );
  check(
    seen.notes.some(n => n.startsWith("Restricted mode skipped the rust entry for the folder core")),
    "the map's notes name the skipped Rust entry",
    seen.notes.join("\n"),
  );
  check(!existsSync(buildMark), "the restricted open ran no build script");
  // A second extraction stays restricted.
  const extracted = await raw("POST", "/api/extract", own, "{}");
  check(extracted.status === 202, "the restricted project extracts again", extracted.body);
  job = await waitForJob();
  check(job?.state === "done", "the second extraction succeeds", JSON.stringify(job));
  seen = await notesOf();
  check(
    seen.notes.some(n => n.startsWith("Restricted mode skipped the rust entry")),
    "after a second extraction, the map still names the skipped entry",
    seen.notes.join("\n"),
  );
  check(!existsSync(buildMark), "the second extraction ran no build script");
  // The help in the page lists the note with the other limits.
  await page.goto(base);
  await page.waitForSelector("#editBtn:not([hidden])");
  await page.click("#aboutBtn");
  const help = await page.innerText("#panel");
  check(
    /What the map leaves out/i.test(help) && /Restricted mode skipped the rust entry/.test(help),
    "the map's help says that restricted mode skipped the Rust entry",
    help,
  );
  await page.screenshot({ path: join(work, "shot-restricted-help.png") });

  check(errors.length === 0, "no console errors", errors.join("\n"));
  await browser.close();
}

main()
  .catch(e => failures.push("the test stopped: " + (e.stack ?? e)))
  .finally(() => {
    stop();
    if (failures.length) {
      console.error(`studio.mjs: ${failures.length} checks failed:\n- ` + failures.join("\n- "));
      console.error("server log:\n" + serverLog.slice(-4000));
      process.exit(1);
    }
    console.error("studio.mjs: every check passed");
  });
