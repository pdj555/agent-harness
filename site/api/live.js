// Live mode: a real model fixes the ledger task inside the harness, in a fresh sandbox.
//
// The browser POSTs here and reads NDJSON back. Each run forks a prepared base sandbox,
// runs scripts/live_run.py, and forwards its lines as they arrive. The sandbox can reach
// one host, the AI Gateway, and its network policy adds the credential on the way out,
// so no key or token ever exists inside the VM.
//
// Spend is bounded three ways, none of which trusts the browser:
//   1. live_run.py stops a run before any model call once it has spent RUN_CAP_USD.
//   2. Each run takes a sandbox named live-<day>-<n>, n <= RUNS_PER_DAY. Names are unique
//      per project, so the count survives restarts and two requests cannot share a slot.
//   3. The runtime cache keeps the day's measured spend and a per-address hourly count.
// With a per-run worst case of about $0.62, RUNS_PER_DAY = 8 keeps a day under $5.

import { createHash, timingSafeEqual } from "node:crypto";
import { readFile } from "node:fs/promises";
import { Sandbox } from "@vercel/sandbox";
import { getCache, ipAddress } from "@vercel/functions";
import { getVercelOidcToken } from "@vercel/oidc";

const REPO = "https://github.com/pdj555/agent-harness.git";
const COMMIT = "e929e0283d2a4356067e8e7b1c307a2bf932c130";
// HARNESS_MODEL is the model to run. The gateway serves it only once the team has AI
// Gateway credit; until then runs use FALLBACK_MODEL, which the free tier serves, and the
// check repeats every ten minutes, so adding credit switches runs over with no redeploy.
const MODEL = process.env.HARNESS_MODEL || "openai/gpt-6.2-sol";
const FALLBACK_MODEL = process.env.HARNESS_FALLBACK_MODEL || "openai/gpt-5.2";
// Live runs are invite-only: the browser sends a code from ACCESS_CODES (comma-separated).
// With no codes configured nobody gets in, so a missing env var fails closed.
const ACCESS_CODES = (process.env.ACCESS_CODES ?? "").split(",").map((c) => c.trim()).filter(Boolean);
const GATEWAY = "ai-gateway.vercel.sh";
const RUNS_PER_DAY = 8;
const TESTS_PER_DAY = 12;
const DAY_CAP_USD = 5;
const RUN_WORST_USD = 0.62;
const PER_ADDRESS_PER_HOUR = 2;
const RUN_TIMEOUT_MS = 4 * 60_000;
const HOME = "/vercel/sandbox";
const ROOT = `${HOME}/repo`;

const day = () => new Date().toISOString().slice(0, 10).replaceAll("-", "");
const line = (obj) => new TextEncoder().encode(JSON.stringify(obj) + "\n");

// The live-mode changes are not on GitHub's main yet, so the function carries them: a patch
// against COMMIT, and the runner itself, which is newer than the patch.
async function payload() {
  const read = (name) => readFile(new URL(`./_payload/${name}`, import.meta.url)).catch(() => null);
  return { patch: await read("live.patch"), runner: await read("live_run.py") };
}

/** The base sandbox: the repo at COMMIT plus the live-mode patch, dependencies installed, stopped. */
async function base({ patch, runner }) {
  const setup = [
    "set -euo pipefail",
    `git clone --quiet ${REPO} ${ROOT}`,
    `cd ${ROOT} && git checkout --quiet ${COMMIT}`,
    patch ? `git apply ${HOME}/live.patch` : "true",
    runner ? `cp ${HOME}/live_run.py scripts/live_run.py` : "true",
    'export PATH="$HOME/.local/bin:$PATH"',
    "command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh -s -- --quiet",
    "uv sync --frozen --extra dev --quiet",
    ".venv/bin/python scripts/live_run.py --help >/dev/null",
  ].join("\n");
  const version = createHash("sha256").update(setup).update(patch ?? "").update(runner ?? "").digest("hex").slice(0, 12);
  const name = `harness-base-${version}`;
  try {
    const found = await Sandbox.get({ name, resume: false });
    if (found.status === "stopped") return name;
    if (found.status === "failed" || found.status === "aborted") await found.delete();
    else throw new Busy("The live sandbox is being prepared. Try again in a minute.");
  } catch (error) {
    if (error instanceof Busy) throw error;
    if (error?.response?.status !== 404 && !/not.?found/i.test(String(error?.message))) throw error;
  }
  const sandbox = await Sandbox.create({
    name,
    timeout: 10 * 60_000,
    resources: { vcpus: 2 },
    tags: { kind: "base" },
    snapshotExpiration: 0,
  });
  try {
    const files = [];
    if (patch) files.push({ path: `${HOME}/live.patch`, content: patch });
    if (runner) files.push({ path: `${HOME}/live_run.py`, content: runner });
    if (files.length) await sandbox.writeFiles(files);
    const done = await sandbox.runCommand({ cmd: "bash", args: ["-lc", setup] });
    if (done.exitCode !== 0) throw new Error(`base setup failed: ${(await done.stderr()).slice(-800)}`);
  } catch (error) {
    // A half-built base must not be found later and forked as if it were ready.
    await sandbox.delete().catch(() => {});
    throw error;
  }
  await sandbox.stop();
  return name;
}

class Busy extends Error {}

/** Take the next numbered slot for today, or say why there is none. */
async function slot(prefix, limit) {
  const taken = await (await Sandbox.list({ namePrefix: prefix, sortBy: "name", limit: 50 })).toArray();
  if (taken.some((s) => ["pending", "running"].includes(s.status))) {
    throw new Busy("Another live run is in progress. Watch a recorded run, or try again in a minute.");
  }
  if (taken.length >= limit) {
    throw new Busy("Today's live runs are used up. They reset at midnight UTC. The recorded runs are in the other tabs.");
  }
  return `${prefix}${String(taken.length + 1).padStart(2, "0")}`;
}

function admitted(request) {
  const given = createHash("sha256").update((request.headers.get("x-access-code") ?? "").trim()).digest();
  if (!(request.headers.get("x-access-code") ?? "").trim()) return false;
  return ACCESS_CODES.some((code) => timingSafeEqual(given, createHash("sha256").update(code).digest()));
}

/** MODEL if the gateway serves it to this team, else FALLBACK_MODEL. A refusal costs nothing. */
async function pickModel(token, cache) {
  if (MODEL === FALLBACK_MODEL) return MODEL;
  const key = `live:served:${MODEL}`;
  const seen = await cache.get(key);
  if (seen === "yes" || seen === "no") return seen === "yes" ? MODEL : FALLBACK_MODEL;
  let ok = true;
  try {
    const res = await fetch(`https://${GATEWAY}/v1/messages`, {
      method: "POST",
      headers: { "x-api-key": token, "anthropic-version": "2023-06-01", "content-type": "application/json" },
      body: JSON.stringify({ model: MODEL, max_tokens: 16, messages: [{ role: "user", content: "ok" }] }),
    });
    ok = res.status !== 402 && res.status !== 403; // only "not on your plan" switches models
  } catch (error) {
    console.error("live: model check", error);
  }
  await cache.set(key, ok ? "yes" : "no", { ttl: 600, name: "live model check" });
  return ok ? MODEL : FALLBACK_MODEL;
}

function policy(token) {
  // The SDK inside sends x-api-key; the gateway also takes a bearer token. Both carry the
  // project's OIDC token, added here at the network edge.
  const headers = { authorization: `Bearer ${token}`, "x-api-key": token };
  return { allow: { [GATEWAY]: [{ transform: [{ headers }] }] } };
}

export async function POST(request) {
  const url = new URL(request.url);
  const scripted = url.searchParams.get("mode") === "scripted";
  const cache = getCache();
  const today = day();
  const address = createHash("sha256").update(ipAddress(request) ?? "unknown").digest("hex").slice(0, 16);

  const refuse = (message, status = 429) =>
    new Response(JSON.stringify({ type: "unavailable", message }) + "\n", {
      status,
      headers: { "content-type": "application/x-ndjson", "cache-control": "no-store" },
    });

  if (!admitted(request)) return refuse("Live runs are invite-only. The recorded runs in the other tabs are the same harness.", 401);

  const hourKey = `live:runs:${address}:${new Date().toISOString().slice(0, 13)}`;
  const spendKey = `live:spend:${today}`;
  const used = Number((await cache.get(hourKey)) ?? 0);
  if (!scripted && used >= PER_ADDRESS_PER_HOUR) return refuse("You've started two live runs this hour. Try again later.");
  const spent = Number((await cache.get(spendKey)) ?? 0);
  if (!scripted && spent + RUN_WORST_USD > DAY_CAP_USD) {
    return refuse("Today's live budget is spent. It resets at midnight UTC. The recorded runs are in the other tabs.");
  }

  let name, source;
  try {
    source = await base(await payload());
    name = await slot(scripted ? `test-${today}-` : `live-${today}-`, scripted ? TESTS_PER_DAY : RUNS_PER_DAY);
  } catch (error) {
    if (error instanceof Busy) return refuse(error.message);
    console.error("live: setup", error);
    return refuse("Live mode could not start. The recorded runs are in the other tabs.", 503);
  }
  if (!scripted) await cache.set(hourKey, used + 1, { ttl: 3600, name: "live per-address count" });

  const token = await getVercelOidcToken();
  const model = scripted ? "scripted" : await pickModel(token, cache);
  const stop = new AbortController();
  request.signal?.addEventListener("abort", () => stop.abort());

  const body = new ReadableStream({
    async start(controller) {
      let sandbox;
      const send = (obj) => {
        try {
          controller.enqueue(line(obj));
        } catch {
          stop.abort();
        }
      };
      try {
        send({ type: "sandbox", name, model });
        sandbox = await Sandbox.fork({
          sourceSandbox: source,
          name,
          persistent: false,
          timeout: RUN_TIMEOUT_MS,
          resources: { vcpus: 2 },
          tags: { kind: scripted ? "test" : "live", day: today },
          networkPolicy: scripted ? "deny-all" : policy(token),
          env: {},
        });
        const command = await sandbox.runCommand({
          cmd: `${ROOT}/.venv/bin/python`,
          args: ["scripts/live_run.py", ...(scripted ? ["--scripted"] : [])],
          cwd: ROOT,
          env: {
            ANTHROPIC_API_KEY: "added-by-the-sandbox-network-policy",
            ANTHROPIC_BASE_URL: `https://${GATEWAY}`,
            HARNESS_MODEL: scripted ? MODEL : model,
            HARNESS_MAX_STEPS: "12",
            PYTHONUNBUFFERED: "1",
          },
          detached: true,
        });
        let pending = "";
        for await (const log of command.logs({ signal: stop.signal })) {
          if (log.stream !== "stdout") continue;
          pending += log.data;
          let at;
          while ((at = pending.indexOf("\n")) >= 0) {
            const text = pending.slice(0, at).trim();
            pending = pending.slice(at + 1);
            if (!text) continue;
            let event;
            try {
              event = JSON.parse(text);
            } catch {
              continue;
            }
            if (event.type === "done" && !scripted && typeof event.cost_usd === "number") {
              const now = Number((await cache.get(spendKey)) ?? 0);
              await cache.set(spendKey, now + event.cost_usd, { ttl: 2 * 86400, name: "live spend today" });
            }
            send(event);
          }
        }
        const finished = await command.wait();
        if (finished.exitCode !== 0) send({ type: "error", message: `The run exited with code ${finished.exitCode}.` });
      } catch (error) {
        if (!stop.signal.aborted) {
          console.error("live: run", error);
          send({ type: "error", message: "The live run stopped early. The recorded runs are in the other tabs." });
        }
      } finally {
        if (sandbox) await sandbox.stop().catch(() => {});
        try {
          controller.close();
        } catch {}
      }
    },
    cancel() {
      stop.abort();
    },
  });

  return new Response(body, {
    headers: {
      "content-type": "application/x-ndjson",
      "cache-control": "no-store",
      "x-accel-buffering": "no",
    },
  });
}

// GET reports the limits. GET ?warm=1 prepares the base sandbox ahead of the first run,
// since that takes about a minute and is shared by every run after it.
export async function GET(request) {
  const out = { model: MODEL, fallback_model: FALLBACK_MODEL, invite_only: true, runs_per_day: RUNS_PER_DAY, day_cap_usd: DAY_CAP_USD };
  if (new URL(request.url).searchParams.get("warm") === "1") {
    try {
      out.base = await base(await payload());
    } catch (error) {
      out.error = error instanceof Busy ? error.message : String(error?.message ?? error).slice(0, 400);
    }
  }
  return new Response(JSON.stringify(out), {
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}
