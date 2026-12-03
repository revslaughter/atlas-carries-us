// End-to-end test of acu's MCP server. A scripted client stands in for a
// language model: it speaks JSON-RPC to `acu mcp` over standard input and
// output, calls every tool on the chi and Cobra examples, and checks the
// answers against facts of the code. Then it drafts a tour step through
// `acu serve` over streamable HTTP, opens the served map in Chromium, and
// checks that the step shows the "Machine-drafted" label. It also starts
// `acu mcp` in the chi folder, which holds no atlas.yaml, and checks text
// mode, the map that --trust builds, and `acu agent-snippet`; and it checks
// the cache of adapter output on an invented Python project.
//
//   node tests/e2e/mcp.mjs <acu program> <work folder>
//
// The examples need their corpus submodules (corpus/go/chi, corpus/go/cobra)
// and the Go adapter. The test copies each atlas.yaml into the work folder
// first, so the drafts never touch examples/. The exit code is 1 when a
// check fails.

import { chromium } from "playwright";
import { spawn, spawnSync } from "node:child_process";
import { request } from "node:http";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repo = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const acu = resolve(process.argv[2] ?? join(repo, "target/release/acu"));
const work = resolve(process.argv[3] ?? join(repo, "out/mcp"));
const failures = [];
const check = (ok, what, detail = "") => {
  if (!ok) failures.push(`${what}${detail ? "\n    " + detail.replace(/\n/g, "\n    ") : ""}`);
};

/** Copies an example's atlas.yaml into the work folder, with its root made absolute. */
function copyConfig(name, folder = name) {
  const src = join(repo, "examples", name, "atlas.yaml");
  const dir = join(work, folder);
  mkdirSync(dir, { recursive: true });
  const text = readFileSync(src, "utf8").replace(/^(\s*root:\s*)(\S+)/m, (_, k, p) => k + resolve(dirname(src), p));
  writeFileSync(join(dir, "atlas.yaml"), text);
  return join(dir, "atlas.yaml");
}

/** Starts `acu mcp` on a config and returns a client that sends requests and waits for their answers. */
function stdioClient(config, extra = []) {
  return stdioClientArgs(["mcp", "-c", config, ...extra]);
}

/** Starts acu with the given arguments and returns a client for its standard input and output. */
function stdioClientArgs(args) {
  const child = spawn(acu, args, { stdio: ["pipe", "pipe", "pipe"] });
  let buf = "";
  let stderr = "";
  const waiting = new Map();
  child.stdout.on("data", d => {
    buf += d;
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim();
      buf = buf.slice(i + 1);
      if (!line) continue;
      const msg = JSON.parse(line);
      if (msg.id !== undefined && waiting.has(msg.id)) {
        waiting.get(msg.id)(msg);
        waiting.delete(msg.id);
      }
    }
  });
  child.stderr.on("data", d => (stderr += d));
  let next = 1;
  const send = (method, params) => {
    const id = next++;
    child.stdin.write(JSON.stringify({ jsonrpc: "2.0", id, method, params }) + "\n");
    return new Promise((res, rej) => {
      const t = setTimeout(() => rej(new Error(`no answer to ${method}; acu wrote:\n${stderr}`)), 120000);
      waiting.set(id, m => {
        clearTimeout(t);
        res(m);
      });
    });
  };
  const notify = (method, params) => child.stdin.write(JSON.stringify({ jsonrpc: "2.0", method, params }) + "\n");
  const close = () =>
    new Promise(res => {
      child.on("exit", res);
      child.stdin.end();
    });
  return { send, notify, close, stderr: () => stderr };
}

/** Opens a session the way an MCP client does. */
async function initialize(c) {
  const r = await c.send("initialize", {
    protocolVersion: "2025-06-18",
    capabilities: {},
    clientInfo: { name: "acu-e2e", version: "1" },
  });
  c.notify("notifications/initialized", {});
  return r;
}

/** Calls a tool and returns its text and whether it failed. */
async function tool(c, name, args = {}) {
  const r = await c.send("tools/call", { name, arguments: args });
  if (r.error) return { text: `protocol error: ${JSON.stringify(r.error)}`, error: true };
  return { text: r.result.content.map(x => x.text).join("\n"), error: !!r.result.isError };
}

/** Waits until the map is ready: acu mcp answers at once, while the adapters may still run. */
async function waitForMap(c, label) {
  let r = await tool(c, "search", { query: "a" });
  for (let i = 0; i < 180 && r.error && r.text.includes("still building"); i++) {
    await new Promise(res => setTimeout(res, 500));
    r = await tool(c, "search", { query: "a" });
  }
  check(!r.text.includes("still building"), `${label}: the map gets ready`, r.text);
}

/** Calls a tool and checks that its text holds each expected piece. */
async function expect(c, label, name, args, pieces, wantError = false) {
  const r = await tool(c, name, args);
  check(r.error === wantError, `${label}: ${name} ${wantError ? "fails" : "succeeds"}`, r.text);
  for (const p of pieces) check(r.text.includes(p), `${label}: ${name} answers with ${JSON.stringify(p)}`, r.text);
  return r.text;
}

/** The facts of each example that the read tools must find. */
const cases = {
  chi: async c => {
    const mux = "go:github.com/go-chi/chi/v5#Mux";
    await expect(c, "chi", "overview", {}, ["Project: chi", "router: Router", "Write tools: on"]);
    await expect(c, "chi", "search", { query: "ServeHTTP" }, ["method Mux.ServeHTTP — mux.go:"]);
    await expect(c, "chi", "search", { query: "middleware", kind: "unit" }, [
      "unit go:pkg:github.com/go-chi/chi/v5/middleware",
    ]);
    await expect(c, "chi", "search", { query: "profiler", kind: "entry_point" }, ["entry_point http:GET /"]);
    await expect(c, "chi", "symbol", { id: "Mux.Get" }, [
      `ID: ${mux}.Get`,
      "Signature: func (mx *Mux) Get(",
      "region Router",
    ]);
    await expect(c, "chi", "symbol", { id: "chi.Router" }, ["interface Router", "Members ("]);
    await expect(c, "chi", "neighbours", { id: "Mux.Get", direction: "out" }, ["calls Mux.handle — exact, mux.go:"]);
    await expect(c, "chi", "neighbours", { id: "chi.Router", direction: "in", kind: "implements" }, [
      "implements Mux — ",
    ]);
    await expect(c, "chi", "path", { from: "Mux.Get", to: "chi.node.InsertRoute" }, ["A chain of", `${mux}.handle`]);
    await expect(c, "chi", "trace", { start: "Mux.routeHTTP", depth: 2 }, ["FindRoute"]);
    await expect(c, "chi", "read_source", { path: "mux.go", start_line: 1, end_line: 3 }, ["    1  package chi"]);
    await expect(c, "chi", "read_source", { path: "Mux.Get" }, ["func (mx *Mux) Get("]);
    await expect(c, "chi", "read_source", { path: "../../../../etc/passwd" }, ["outside the project"], true);
    await expect(c, "chi", "read_source", { path: "/etc/passwd" }, ["relative"], true);
    await expect(c, "chi", "check", {}, ["passes the check"]);
  },
  cobra: async c => {
    const cmd = "go:github.com/spf13/cobra#Command";
    await expect(c, "cobra", "overview", {}, ["Project:", "Tour:"]);
    await expect(c, "cobra", "search", { query: "ExecuteC" }, ["method Command.ExecuteC — command.go:"]);
    await expect(c, "cobra", "symbol", { id: "Command.Execute" }, [
      `ID: ${cmd}.Execute`,
      "Signature: func (c *Command) Execute() error",
    ]);
    await expect(c, "cobra", "neighbours", { id: "Command.Execute", direction: "out", kind: "calls" }, [
      "calls Command.ExecuteC — exact, command.go:",
    ]);
    await expect(c, "cobra", "path", { from: "Command.Execute", to: "Command.execute" }, [
      "A chain of",
      `${cmd}.ExecuteC`,
    ]);
    await expect(c, "cobra", "trace", { start: "Command.ExecuteC", depth: 1 }, [`${cmd}.execute`]);
    await expect(c, "cobra", "read_source", { path: "command.go", start_line: 1, end_line: 40 }, ["package cobra"]);
    await expect(c, "cobra", "check", {}, ["passes the check"]);
  },
};

/** Runs the read tools and the write tools on one example over standard input and output. */
async function stdioRun(name) {
  const config = copyConfig(name);
  const c = stdioClient(config);
  const init = await initialize(c);
  check(init.result?.serverInfo?.name === "acu", `${name}: initialize names acu`, JSON.stringify(init));
  // The write tools show from the start, while the map may still build.
  const list = await c.send("tools/list", {});
  const names = (list.result?.tools ?? []).map(t => t.name);
  check(names.length === 11, `${name}: tools/list offers 11 tools`, names.join(", "));
  await waitForMap(c, name);
  await cases[name](c);

  // Write tools: a region, the description and a tour step, each with a mark.
  await expect(
    c,
    name,
    "draft_description",
    { text: "A drafted overview.\n\nIt has two paragraphs.", model: "e2e-model" },
    ["the project description", "drafted by e2e-model"],
  );
  const steps = (await tool(c, "overview")).text.match(/^ {2}\d+\. /gm)?.length ?? 0;
  await expect(
    c,
    name,
    "draft_tour_step",
    { title: "A drafted step", text: "This step comes from a test.", view: "overview", model: "e2e-model" },
    [`tour step ${steps + 1}`],
  );
  await expect(
    c,
    name,
    "draft_tour_step",
    { title: "Gone", text: "x", view: "symbol", target: "No.Such.Symbol" },
    ["acu wrote nothing"],
    true,
  );
  await expect(
    c,
    name,
    "draft_region",
    { id: "drafted", name: "Drafted region", paths: ["no/such/folder"], description: "Nothing yet." },
    ["region drafted", "holds no units", "drafted by a model in acu-e2e"],
  );
  await expect(c, name, "overview", {}, [
    "[drafted by e2e-model, not checked]",
    "A drafted step (overview) [drafted by e2e-model",
  ]);
  await c.close();
  const text = readFileSync(config, "utf8");
  check(
    text.includes('descriptionDrafted: { by: e2e-model, at: "'),
    `${name}: atlas.yaml holds the description's mark`,
    text,
  );
  check(text.includes('  - title: "A drafted step"'), `${name}: atlas.yaml holds the step`, text);
  check(text.startsWith("# "), `${name}: atlas.yaml keeps its opening comment`, text.slice(0, 200));

  // --read-only hides and refuses the write tools.
  const ro = stdioClient(config, ["--read-only"]);
  await initialize(ro);
  await waitForMap(ro, `${name} --read-only`);
  const roList = await ro.send("tools/list", {});
  check((roList.result?.tools ?? []).length === 8, `${name}: --read-only offers 8 tools`);
  await expect(ro, name, "draft_description", { text: "x" }, ["--read-only"], true);
  await ro.close();
}

/** Reads one JSON-RPC answer from a streamable HTTP response, which may come as an event stream. */
async function httpAnswer(res) {
  const body = await res.text();
  if ((res.headers.get("content-type") ?? "").includes("text/event-stream")) {
    for (const block of body.split(/\n\n/)) {
      const data = block
        .split("\n")
        .filter(l => l.startsWith("data:"))
        .map(l => l.slice(5).trim())
        .join("");
      if (data) {
        const m = JSON.parse(data);
        if (m.id !== undefined) return m;
      }
    }
    throw new Error("no answer in the event stream: " + body);
  }
  return JSON.parse(body);
}

/** Drafts a tour step through `acu serve` and checks that the viewer labels it. */
async function httpRun(name) {
  const config = copyConfig(name, name + "-http");
  const port = 20000 + Math.floor(Math.random() * 20000);
  const addr = `127.0.0.1:${port}`;
  const child = spawn(acu, ["serve", "-c", config, "--addr", addr, "--allow-host", "Fwd.Example:9999"], {
    stdio: ["ignore", "ignore", "pipe"],
  });
  try {
    await httpSession(name, child, addr);
  } finally {
    child.kill("SIGINT");
  }
}

/** Waits for `acu serve` to listen, drafts a step over HTTP, and checks the viewer. */
async function httpSession(name, child, addr) {
  let stderr = "";
  await new Promise((res, rej) => {
    const t = setTimeout(() => rej(new Error("acu serve did not start:\n" + stderr)), 120000);
    // Wait for all three start lines in full; standard error arrives in pieces.
    child.stderr.on("data", d => {
      stderr += d;
      if (/serving the map at [^\n]*\n[^\n]*Bearer [0-9a-f]{64}[^\n]*\n[^\n]*--allow-host[^\n]*\n/.test(stderr)) {
        clearTimeout(t);
        res();
      }
    });
    child.on("exit", () => rej(new Error("acu serve stopped:\n" + stderr)));
  });
  const token = stderr.match(/\?token=([0-9a-f]{64}) /)?.[1] ?? "";
  check(token !== "", `${name} over HTTP: acu serve prints the address with the token`, stderr);
  check(
    stderr.includes(" and fwd.example:9999;"),
    `${name} over HTTP: the start line names the forwarded name`,
    stderr,
  );

  // The Host rule of acu serve on a loopback address (issue #43).
  const [hostName, port] = addr.split(":");
  /** Sends one GET with any Host, which fetch cannot set, and returns the status and body. */
  const asHost = (h, path, headers = {}) =>
    new Promise((ok, fail) => {
      const req = request({ host: hostName, port: Number(port), path, headers: { ...headers, Host: h } }, res => {
        let body = "";
        res.on("data", d => (body += d));
        res.on("end", () => ok({ status: res.statusCode, body }));
      });
      req.on("error", fail);
      req.end();
    });
  const evil = await asHost("evil.example", "/");
  check(
    evil.status === 403 && evil.body.includes("--allow-host evil.example"),
    `${name} over HTTP: a page for a foreign Host gets 403 with the flag to add`,
    evil.body,
  );
  // With the token: the mark still stays off, because the API refuses that name.
  const fwd = await asHost("fwd.example:9999", "/", { Authorization: `Bearer ${token}` });
  check(
    fwd.status === 200 && !fwd.body.includes("acu-api"),
    `${name} over HTTP: an allowed name sees the map, without the API mark`,
    fwd.status,
  );
  const fwdData = await asHost("fwd.example:9999", "/data/atlas.json");
  check(fwdData.status === 200, `${name} over HTTP: an allowed name reads the data`, fwdData.status);
  const fwdApi = await asHost("fwd.example:9999", "/api/state", { Authorization: `Bearer ${token}` });
  check(fwdApi.status === 403, `${name} over HTTP: an allowed name reaches no API call, token or not`, fwdApi.status);
  const otherPort = await asHost("fwd.example:9998", "/");
  check(otherPort.status === 403, `${name} over HTTP: the allowed name with another port gets 403`, otherPort.status);
  const auth = { authorization: `Bearer ${token}` };
  const url = `http://${addr}/mcp`;
  let session = null;
  const post = async (msg, answer = true) => {
    const headers = { ...auth, "content-type": "application/json", accept: "application/json, text/event-stream" };
    if (session) headers["mcp-session-id"] = session;
    headers["mcp-protocol-version"] = "2025-06-18";
    const res = await fetch(url, { method: "POST", headers, body: JSON.stringify(msg) });
    session = res.headers.get("mcp-session-id") ?? session;
    if (!answer) return res.status;
    return httpAnswer(res);
  };
  const init = await post({
    jsonrpc: "2.0",
    id: 1,
    method: "initialize",
    params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "acu-e2e-http", version: "1" } },
  });
  check(init.result?.serverInfo?.name === "acu", `${name} over HTTP: initialize names acu`, JSON.stringify(init));
  await post({ jsonrpc: "2.0", method: "notifications/initialized", params: {} }, false);

  // A client without the token must not reach the server.
  const bare = await fetch(url, {
    method: "POST",
    headers: { "content-type": "application/json", accept: "application/json, text/event-stream" },
    body: JSON.stringify({ jsonrpc: "2.0", id: 8, method: "tools/list", params: {} }),
  });
  check(bare.status === 401, `${name} over HTTP: a client without the token gets 401 (status ${bare.status})`);

  // A page on another site must not reach the server, even with the token.
  const foreign = await fetch(url, {
    method: "POST",
    headers: {
      ...auth,
      "content-type": "application/json",
      accept: "application/json, text/event-stream",
      origin: "http://evil.example",
    },
    body: JSON.stringify({ jsonrpc: "2.0", id: 9, method: "tools/list", params: {} }),
  });
  check(foreign.status === 403, `${name} over HTTP: a foreign origin gets 403 (status ${foreign.status})`);

  const draft = await post({
    jsonrpc: "2.0",
    id: 2,
    method: "tools/call",
    params: {
      name: "draft_tour_step",
      arguments: {
        title: "Drafted over HTTP",
        text: "Mux.Get registers a GET route.",
        view: "symbol",
        target: "Mux.Get",
        position: 1,
        model: "e2e-http-model",
      },
    },
  });
  const text = draft.result?.content?.map(x => x.text).join("\n") ?? JSON.stringify(draft);
  check(draft.result && !draft.result.isError, `${name} over HTTP: draft_tour_step succeeds`, text);

  // The served map shows the step at once, with the label.
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  const errors = [];
  page.on("console", m => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", e => errors.push(String(e)));
  // Without the token, the map shows with a note in place of the editor,
  // and the page calls no API.
  const calls = [];
  const onRequest = r => calls.push(new URL(r.url()).pathname);
  page.on("request", onRequest);
  await page.goto(`http://${addr}/`);
  await page.waitForFunction(() => window.atlas, null, { timeout: 15000 });
  page.off("request", onRequest);
  check(await page.isVisible("#tokenNote"), `${name} over HTTP: without the token, the note replaces the editor`);
  check(await page.isHidden("#editBtn"), `${name} over HTTP: without the token, the Edit button stays hidden`);
  check(
    !calls.some(c => c.startsWith("/api/")),
    `${name} over HTTP: without the token, the page calls no API`,
    calls.join("\n"),
  );
  await page.goto(`http://${addr}/?token=${token}`);
  await page.waitForFunction(() => window.atlas, null, { timeout: 15000 });
  check(await page.isHidden("#tokenNote"), `${name} over HTTP: with the token, the note stays hidden`);
  check(await page.isVisible("#editBtn"), `${name} over HTTP: with the token, the Edit button shows`);
  await page.click("#tourBtn");
  await page.waitForTimeout(300);
  const card = (await page.locator("#tour").textContent()) ?? "";
  check(card.includes("Drafted over HTTP"), `${name} over HTTP: the first tour step shows the drafted step`, card);
  check(card.includes("Machine-drafted."), `${name} over HTTP: the drafted step shows the Machine-drafted label`, card);
  check(card.includes("e2e-http-model"), `${name} over HTTP: the label names the model`, card);
  await page.click("#tNext");
  await page.waitForTimeout(300);
  const second = (await page.locator("#tour").textContent()) ?? "";
  check(!second.includes("Machine-drafted."), `${name} over HTTP: a step that a person wrote shows no label`, second);
  check(errors.length === 0, `${name} over HTTP: the page logs no errors`, errors.join("\n"));
  await browser.close();
}

/** Serves a finished atlas.json with `-d`: read_source needs `--root`, and says so without it. */
async function dataRun(name, corpus) {
  const data = join(work, `${name}.json`);
  const ex = spawnSync(acu, ["extract", "-c", copyConfig(name), "-o", data], { encoding: "utf8" });
  check(ex.status === 0, `${name}: acu extract for -d`, ex.stderr);
  const bare = stdioClientArgs(["mcp", "-d", data]);
  await initialize(bare);
  await expect(bare, `${name} -d`, "read_source", { path: "mux.go", start_line: 1, end_line: 1 }, ["--root"], true);
  await expect(bare, `${name} -d`, "overview", {}, ["Write tools: off"]);
  await bare.close();
  const rooted = stdioClientArgs(["mcp", "-d", data, "--root", join(repo, corpus)]);
  await initialize(rooted);
  await expect(rooted, `${name} -d --root`, "read_source", { path: "mux.go", start_line: 1, end_line: 1 }, [
    "    1  package chi",
  ]);
  await expect(rooted, `${name} -d --root`, "read_source", { path: ".git", start_line: 1 }, ["hidden"], true);
  await rooted.close();
}

/** Starts `acu mcp` in a folder without atlas.yaml: text mode at once, then, with --trust, the map. */
async function folderRun() {
  const root = join(repo, "corpus/go/chi");
  const untrusted = stdioClientArgs(["mcp", "--root", root]);
  const init = await initialize(untrusted);
  check(
    (init.result?.instructions ?? "").includes("Call overview first"),
    "folder: the instructions point at overview",
    JSON.stringify(init.result),
  );
  await expect(untrusted, "folder", "overview", {}, [
    "Project: chi",
    "--trust",
    "Readme (README.md): chi",
    "middleware/",
  ]);
  await expect(untrusted, "folder", "search", { query: "Mux" }, ["--trust"], true);
  await expect(untrusted, "folder", "read_source", { path: "mux.go", start_line: 1, end_line: 1 }, [
    "    1  package chi",
  ]);
  await untrusted.close();
  const trusted = stdioClientArgs(["mcp", "--root", root, "--trust"]);
  await initialize(trusted);
  let r = await tool(trusted, "search", { query: "NewRouter" });
  for (let i = 0; i < 120 && r.error && r.text.includes("still building"); i++) {
    await new Promise(res => setTimeout(res, 1000));
    r = await tool(trusted, "search", { query: "NewRouter" });
  }
  check(!r.error && r.text.includes("function NewRouter — chi.go:"), "folder --trust: search finds NewRouter", r.text);
  await expect(trusted, "folder --trust", "overview", {}, [
    "acu found no atlas.yaml",
    "Entry points (",
    "Units that other units use most",
    "Write tools: off",
  ]);
  await expect(trusted, "folder --trust", "draft_description", { text: "x" }, ["no atlas.yaml"], true);
  await trusted.close();
  const snippet = spawnSync(acu, ["agent-snippet", "--root", root], { encoding: "utf8" });
  check(
    snippet.status === 0 && snippet.stdout.includes(`"--root"`) && snippet.stdout.includes("overview"),
    "agent-snippet",
    snippet.stdout + snippet.stderr,
  );
}

/** Checks the cache of adapter output on an invented Python project: a fresh hit, a stale hit with its note, and the rebuild. */
async function cacheRun() {
  const dir = join(work, "cached");
  rmSync(dir, { recursive: true, force: true });
  mkdirSync(join(dir, "shelf"), { recursive: true });
  writeFileSync(
    join(dir, "atlas.yaml"),
    "version: 1\nproject:\n  name: Shelf\nlanguages:\n  - adapter: python\n    root: .\n",
  );
  writeFileSync(join(dir, "shelf", "__init__.py"), '"""An invented shelf of books."""\n');
  const core = join(dir, "shelf", "core.py");
  writeFileSync(
    core,
    '"""Shelving rules."""\n\n\ndef shelve(book):\n    """Puts a book on the shelf."""\n    return book\n',
  );
  const config = join(dir, "atlas.yaml");
  const first = stdioClient(config);
  await initialize(first);
  await waitForMap(first, "cache, first start");
  await first.close();
  check(!first.stderr().includes("from the cache"), "cache: the first start runs the adapter", first.stderr());

  const fresh = stdioClient(config);
  await initialize(fresh);
  const hit = await expect(fresh, "cache, fresh hit", "search", { query: "shelve" }, ["function shelve — "]);
  check(!hit.includes("Note:"), "cache: a fresh hit carries no note", hit);
  await fresh.close();
  check(fresh.stderr().includes("from the cache"), "cache: the second start takes the cache", fresh.stderr());

  writeFileSync(
    core,
    readFileSync(core, "utf8") + '\n\ndef unshelve(book):\n    """Takes a book off the shelf."""\n    return book\n',
  );
  const stale = stdioClient(config);
  await initialize(stale);
  await expect(stale, "cache, stale hit", "search", { query: "shelve" }, [
    "Note: 1 file changed since this map (out/mcp/cached/shelf/core.py)",
    "function shelve — ",
  ]);
  let r = await tool(stale, "search", { query: "unshelve" });
  for (let i = 0; i < 120 && (r.error || !r.text.includes("function unshelve — ")); i++) {
    await new Promise(res => setTimeout(res, 500));
    r = await tool(stale, "search", { query: "unshelve" });
  }
  check(
    r.text.includes("function unshelve — ") && !r.text.includes("Note:"),
    "cache: the rebuilt map replaces the stale one",
    r.text,
  );
  await stale.close();

  // A tour step that names a new function does not fit the cached map. The server
  // must start anyway, show the files, and build a map that fits.
  writeFileSync(
    join(dir, "shelf", "extra.py"),
    '"""Extra shelves."""\n\n\ndef stack(book):\n    """Stacks a book."""\n    return book\n',
  );
  writeFileSync(
    config,
    readFileSync(config, "utf8") +
      "tour:\n  - title: Stack a book\n    open: { view: symbol, name: stack }\n    text: One function stacks a book.\n",
  );
  const misfit = stdioClient(config);
  await initialize(misfit);
  await waitForMap(misfit, "cache, a config that the cache does not fit");
  await expect(misfit, "cache, misfit", "search", { query: "stack" }, ["function stack — "]);
  await misfit.close();
  check(
    misfit.stderr().includes("does not fit the config now"),
    "cache: a cached map that the config does not fit makes way for a new run",
    misfit.stderr(),
  );

  const clean = spawnSync(acu, ["cache", "clean", "--root", dir], { encoding: "utf8" });
  check(
    clean.status === 0 && /deleted [1-9]\d* cached file/.test(clean.stderr),
    "cache: acu cache clean deletes the entries",
    clean.stderr,
  );
}

mkdirSync(work, { recursive: true });
// Keep the cache of adapter output inside the work folder, and start it
// empty, so that an earlier run's maps do not answer for this one.
process.env.XDG_CACHE_HOME = join(work, "cache");
rmSync(process.env.XDG_CACHE_HOME, { recursive: true, force: true });
await cacheRun();
console.log("mcp: the cache of adapter output: done");
await folderRun();
console.log("mcp: chi without atlas.yaml: done");
for (const name of ["chi", "cobra"]) {
  await stdioRun(name);
  console.log(`mcp: ${name} over standard input and output: done`);
}
await dataRun("chi", "corpus/go/chi");
console.log("mcp: chi from a finished atlas.json: done");
await httpRun("chi");
console.log("mcp: chi over streamable HTTP and the viewer: done");
if (failures.length) {
  console.error("mcp test failed:\n  " + failures.join("\n  "));
  process.exit(1);
}
console.log("mcp test passed");
