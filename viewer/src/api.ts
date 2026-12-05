/**
 * Calls to the studio's API under `/api/`, which `acu serve -c` and
 * `acu studio` answer. A static site built with `acu build` has no API;
 * {@link loadState} then returns null and the viewer shows no editor.
 * docs/studio.md lists the calls.
 *
 * @packageDocumentation
 */

/** A job of the server: an extraction, the opening of a project, or a clone. */
export interface Job {
  /** The job's number, from 1. */
  id: number;
  /** What the job does: extract, open or clone. */
  kind: string;
  /** Whether the job runs, finished, or failed. */
  state: "running" | "done" | "failed";
  /** The lines of progress so far. */
  log: string[];
  /** Why the job failed. */
  error?: string | null;
  /** The folder that the job opened or cloned. */
  path?: string | null;
}

/** What GET /api/state reports. */
export interface ServerState {
  /** The command that runs the server. */
  mode: "serve" | "studio";
  /** True when a map shows. */
  map: boolean;
  /** True when the editor may change atlas.yaml. */
  writable: boolean;
  /** Why the editor may not change atlas.yaml. */
  why?: string | null;
  /** The open project: its atlas.yaml, its folder and its name. */
  project?: { config: string; dir: string; name?: string } | null;
  /** The last job. */
  job?: Job | null;
  /** True when the server offers the setup screen (acu studio). */
  setup: boolean;
  /** The folder that the folder picker shows. */
  browseRoot?: string | null;
  /** The folder that receives clones. */
  workspace?: string | null;
}

/** The answer of one call: whether it worked, its status, and its JSON body. */
export interface Answer<T = any> {
  /** True for a status from 200 to 299. */
  ok: boolean;
  /** The HTTP status, or 0 when the server does not answer. */
  status: number;
  /** The JSON body; on failure it holds `error`. */
  data: T;
}

/** What a call says when acu refuses it for want of the session token: a restart or cleared site data. */
export const SESSION_ENDED =
  "acu: the session ended, because acu restarted or the browser cleared this site's data. Keep this tab open: open the address that acu printed in a new tab, then come back here and try again.";

/** The local storage key that keeps the session value; local storage stays with one origin, so with one port. */
export const SESSION_KEY = "acu-session";

/** The header that carries the session value on each call. */
export const SESSION_HEADER = "X-Acu-Session";

/**
 * Reads the API mark that acu serve and acu studio put in the page: "1" when
 * the editor can write, "read" when writes stay off, or null on a static site
 * or a forwarded name, which have no API to ask.
 */
export function apiMark(): "1" | "read" | null {
  const v = document.querySelector('meta[name="acu-api"]')?.getAttribute("content");
  return v === "1" || v === "read" ? v : null;
}

/** Reads the stored session value, or null when none waits or the browser refuses storage. */
export function storedSession(): string | null {
  try {
    return localStorage.getItem(SESSION_KEY);
  } catch {
    return null;
  }
}

/** Gives the header that carries the stored session value, or no header without one. */
export function sessionHeaders(): Record<string, string> {
  const v = storedSession();
  return v ? { [SESSION_HEADER]: v } : {};
}

/**
 * Takes the one-time code from a fragment of the form `#acu=<code>`, which
 * acu's redirect after `?token=` adds, and removes the fragment from the
 * address, so the router never sees it and the history keeps no code.
 * Returns null for any other fragment.
 */
export function takeCode(): string | null {
  const m = /^#acu=([0-9a-f]{64})$/.exec(location.hash);
  if (!m) return null;
  history.replaceState(history.state, "", location.pathname + location.search);
  return m[1];
}

/**
 * Trades a one-time code for the session value at `POST /api/session`, and
 * keeps the value in local storage for every tab of this address. Returns
 * whether the trade worked; on failure any older value stays.
 */
export async function startSession(code: string): Promise<boolean> {
  try {
    const res = await fetch("api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Acu-Studio": "1" },
      body: JSON.stringify({ code }),
    });
    if (!res.ok) return false;
    const v = (await res.json())?.session;
    if (typeof v !== "string" || !v) return false;
    localStorage.setItem(SESSION_KEY, v);
    return true;
  } catch {
    return false;
  }
}

/**
 * Says whether the editor could write here. Ask it after {@link loadState}
 * gave null: the page then holds no session value, or an old one, and should
 * say how to get the editor.
 */
export function editorNeedsSession(): boolean {
  return apiMark() === "1";
}

/** Gives the answer of a failed call: a 401 gets {@link SESSION_ENDED}, any other keeps the server's error. */
export function failure(status: number, data: any): any {
  return status === 401 ? { ...(data ?? {}), error: SESSION_ENDED } : data;
}

/**
 * Reads the server's state, or returns null when no API answers: on a static
 * site that lacks the page mark, and on a page without the session value,
 * which would meet only refusals.
 */
export async function loadState(): Promise<ServerState | null> {
  // acu serve and acu studio mark the page; a static site has no API to ask.
  if (!apiMark() || !storedSession()) return null;
  try {
    const res = await fetch("api/state", { headers: { Accept: "application/json", ...sessionHeaders() } });
    if (!res.ok || !(res.headers.get("content-type") ?? "").includes("application/json")) return null;
    return (await res.json()) as ServerState;
  } catch {
    return null;
  }
}

/** Sends one call with the session value. A changing call also carries the header that the API demands of the studio's own page. */
export async function call<T = any>(path: string, body?: unknown): Promise<Answer<T>> {
  // Read the value at each call: another tab may have traded a newer one.
  const init: RequestInit =
    body === undefined
      ? { headers: sessionHeaders() }
      : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Acu-Studio": "1", ...sessionHeaders() },
          body: JSON.stringify(body),
        };
  try {
    const res = await fetch("api/" + path, init);
    let data: any = null;
    try {
      data = await res.json();
    } catch {
      data = { error: `acu: the server answered ${res.status} without JSON` };
    }
    return { ok: res.ok, status: res.status, data: res.ok ? data : failure(res.status, data) };
  } catch {
    return {
      ok: false,
      status: 0,
      data: { error: "acu: the server does not answer; check that acu still runs" } as any,
    };
  }
}

/** Waits until a job ends, and hands each state to `onTick` on the way. */
export async function waitJob(onTick: (j: Job) => void, everyMs = 400): Promise<Job | null> {
  for (;;) {
    const a = await call<{ job: Job | null }>("job");
    const j = a.data?.job ?? null;
    if (!a.ok || !j) return j;
    onTick(j);
    if (j.state !== "running") return j;
    await new Promise(r => setTimeout(r, everyMs));
  }
}
