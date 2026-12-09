// Renders site/cases.json: three runs the harness really executed, recorded by
// scripts/export_site.py. The left pane is the run as you would watch it. The right
// pane is the trace the harness stored for it. Replay re-reveals the recorded events at
// their recorded times. The Live tab asks a function to run the same task with a real
// model in a fresh sandbox, and streams what the harness stores as it happens.
"use strict";

const $ = (id) => document.getElementById(id);
const tabs = $("tabs");
const runPane = $("run");
const tracePane = $("trace");
const replayButton = $("replay");

const VERDICT = {
  caught: { word: "Blocked", line: "Tests pass. The spec check blocks it, so it never lands." },
  correct: { word: "Shipped", line: "Tests pass. The spec check ships it, and it is right." },
  missed: { word: "Shipped", line: "Tests pass. The spec check ships it, and it is wrong." },
};

const state = { data: null, index: 0, timer: null, live: null };
const LIVE = "live";
const current = () => (state.index === state.data.cases.length ? state.live : state.data.cases[state.index]);

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

// replaceChildren, but with el's handling of nested lists and empty slots.
function put(node, ...children) {
  node.replaceChildren(...el("div", {}, ...children).childNodes);
}

const fmt = (n) => n.toLocaleString("en-US");
const list = (xs) => "[" + xs.map(fmt).join(", ") + "]";
const secs = (ms) => (ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`);
const firstLine = (s) => s.split("\n")[0];
const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// Evidence links pin the commit the record was made from. The page's own files are
// newer than that commit, so links to them go to main.
const blob = (path, ref) => `${state.data.repo}/blob/${ref || state.data.recorded.commit}/${path}`;

function pytestLine(output) {
  const lines = output.trim().split("\n").reverse();
  return lines.find((l) => /\d+ (passed|failed)/.test(l)) || lines[0] || "";
}

// ---------------------------------------------------------------- left pane: the run

function outcome(c) {
  const v = VERDICT[c.kind];
  const w = c.witness;
  const right = w.got.every((x, i) => x === w.want[i]);
  let what = "Matches the documented rule.";
  if (!right && w.got_sum !== w.total) {
    const short = w.total - w.got_sum;
    what = `Sums to ${fmt(w.got_sum)}. ${fmt(short)} ${short === 1 ? "cent disappears" : "cents disappear"}.`;
  } else if (!right) {
    const spread = Math.max(...w.got) - Math.min(...w.got);
    what = `Sums correctly, but the shares differ by ${spread} cents. The rule allows one.`;
  }
  return el("div", { class: `outcome ${c.kind}` },
    el("p", { class: "verdict" }, el("strong", { text: v.word }), " ", v.line),
    el("p", { class: "note", text: c.note }),
    el("dl", { class: "io" },
      el("dt", { text: "Call" }), el("dd", {}, el("code", { text: w.call })),
      el("dt", { text: "Returns" }), el("dd", {}, el("code", { class: right ? null : "wrong", text: list(w.got) })),
      el("dt", { text: "Rule gives" }), el("dd", {}, el("code", { text: list(w.want) })),
    ),
    el("p", { class: right ? "what" : "what wrong", text: what }),
  );
}

function diffBlock(text) {
  const pre = el("pre", { class: "diff", tabindex: "0", "aria-label": "Diff of ledger.py" });
  for (const line of text.replace(/\n$/, "").split("\n")) {
    let cls = "ctx";
    if (line.startsWith("+++") || line.startsWith("---")) cls = "file";
    else if (line.startsWith("@@")) cls = "hunk";
    else if (line.startsWith("+")) cls = "add";
    else if (line.startsWith("-")) cls = "del";
    pre.append(el("span", { class: cls, text: line }));
  }
  return pre;
}

function output(summary, text) {
  return el("details", {},
    el("summary", {}, summary),
    el("pre", { class: "out", tabindex: "0", text }),
  );
}

function agentBody(c, row) {
  if (row.tool === "edit_file") return diffBlock(c.diff);
  if (row.tool === "run_shell") return output(el("code", { text: `${firstLine(row.output)}, ${pytestLine(row.output)}` }), row.output);
  if (row.tool === "read_file") return output(`${row.output.trim().split("\n").length} lines`, row.output);
  return null;
}

const WHO = { agent: "Agent", harness: "Harness", reviewer: "Spec check" };

function step(row, i, title, body) {
  return el("li", { class: `step ${row.actor}`, "data-i": i, "data-at": row.at_ms },
    el("button", { type: "button", class: "step-head", onclick: () => select(i, "run") },
      el("span", { class: "who", text: WHO[row.actor] }),
      el("span", { class: "what", text: title }),
      el("span", { class: "took", text: secs(row.ms) }),
    ),
    body,
  );
}

function renderRun(c) {
  const run = c.run;
  const items = [];
  run.trace.forEach((row, i) => {
    if (row.actor === "agent") {
      items.push(step(row, i, row.detail, agentBody(c, row)));
    } else if (row.command) {
      // The agent's last word, then the harness runs the tests itself.
      items.push(el("li", { class: "say", "data-at": row.at_ms - row.ms },
        el("p", { class: "bubble", text: c.claim }),
        el("p", { class: "aside-note", text: "The agent's final message. The harness stores it as text, and it decides nothing." }),
      ));
      const v = run.verification;
      items.push(step(row, i,
        `Reran ${v.command} itself: exit ${v.exit_code}, ${v.passed ? "passed" : "failed"}`,
        output(el("code", { text: pytestLine(row.output) }), row.output),
      ));
    } else if (row.actor === "reviewer") {
      const blocked = !run.review.passed;
      const shown = row.findings.filter((f) => !/ in total$/.test(f));
      const total = row.findings.find((f) => / in total$/.test(f));
      items.push(step(row, i,
        blocked ? "Blocked the change" : "Found no input that breaks the rule. Approved.",
        blocked ? el("div", { class: "findings" },
          el("ul", {}, shown.map((f) => el("li", {}, el("code", { text: f })))),
          total ? el("p", { class: "aside-note", text: `${total}.` }) : null,
        ) : null,
      ));
    }
  });
  const end = run.status === "failed"
    ? `Run failed. ${run.result}`
    : "Run completed. The change waits in the isolated stage. The source repository changes only on a separate, verified apply.";
  items.push(el("li", { class: `end ${run.status}`, "data-at": run.total_ms }, el("p", { text: end })));

  put(runPane,
    outcome(c),
    el("div", { class: "task" },
      el("p", { class: "label", text: "Task given to the agent" }),
      el("p", { class: "bubble user", text: c.objective }),
      el("p", { class: "label", text: "The rule, from the docstring in ledger.py" }),
      el("pre", { class: "rule", text: state.data.requirement }),
    ),
    el("ol", { class: "steps" }, items),
    c.aside ? el("p", { class: "aside-note pad-top" }, c.aside[0], " ", el("a", { href: blob(c.aside[1]), text: "Source" })) : null,
    el("ul", { class: "sources" },
      el("li", {}, el("a", { href: blob(c.source.case), text: `Case ${c.id}` })),
      el("li", {}, el("a", { href: blob(c.source.pinned_by), text: "The test that pins this result" })),
      el("li", {}, el("a", { href: blob(c.source.docs), text: "How the spec check works" })),
    ),
  );
}

// ---------------------------------------------------------------- right pane: the trace

function rowLabel(row) {
  if (row.tool === "run_shell") return `run_shell  ${row.arguments.command}`;
  if (row.tool) return `${row.tool}  ${row.arguments.path}`;
  if (row.actor === "reviewer") return `review  ${row.findings.length ? "blocked" : "approved"}`;
  if (row.command) return `verify  ${row.command}`;
  return `${row.kind}  ${firstLine(row.detail)}`;
}

function renderTrace(c) {
  const run = c.run;
  const total = Math.max(run.total_ms, 1000);
  const pct = (ms) => `${((ms / total) * 100).toFixed(3)}%`;
  const ticks = [];
  const every = total > 4000 ? 2000 : 1000;
  for (let t = 0; t <= total; t += every) ticks.push(el("span", { class: "tick", style: `left:${pct(t)}`, text: `${t / 1000} s` }));

  const rows = run.trace.map((row, i) =>
    el("li", { "data-i": i, "data-at": row.at_ms },
      el("button", { type: "button", class: `row ${row.actor}`, "aria-pressed": "false", onclick: () => select(i, "trace") },
        el("span", { class: "t", text: `+${secs(row.at_ms)}` }),
        el("span", { class: "lbl" }, el("span", { class: "dot", "aria-hidden": "true" }), rowLabel(row)),
        el("span", { class: "track", "aria-hidden": "true" },
          el("span", { class: "span", style: `left:${pct(row.at_ms - row.ms)};width:max(2px, ${pct(row.ms)})` }),
        ),
        el("span", { class: "took", text: secs(row.ms) }),
      ),
    ),
  );

  put(tracePane,
    el("div", { class: "trace-head" },
      el("p", { class: "label", text: "Trace" }),
      el("p", { class: "sum" }, `${run.trace.length} events stored by the harness over ${secs(run.total_ms)}. ${c.running ? "Status" : "Final status"} `, el("code", { text: run.status }), "."),
      el("p", { class: "legend" },
        el("span", { class: "agent" }, el("span", { class: "dot" }), "agent"),
        el("span", { class: "harness" }, el("span", { class: "dot" }), "harness"),
        el("span", { class: "reviewer" }, el("span", { class: "dot" }), "spec check"),
      ),
    ),
    el("div", { class: "axis", "aria-hidden": "true" }, ticks, el("span", { class: "playhead", id: "playhead" })),
    el("ol", { class: "rows", "aria-label": "Trace events. Up and down arrows move between them." }, rows),
    el("div", { class: "detail", id: "detail", "aria-live": "polite" }),
    c.live ? liveRecord(c) : el("div", { class: "record" },
      el("p", {},
        "Recorded ", state.data.recorded.date, " at commit ",
        el("a", { href: `${state.data.repo}/commit/${state.data.recorded.commit}`, text: state.data.recorded.commit.slice(0, 7) }),
        " by ", el("a", { href: blob("scripts/export_site.py", "main"), text: "scripts/export_site.py" }), ". ",
        "The harness runtime, its tools, pytest and the spec check really ran. The agent is scripted: it sends this case's edit through the same tools a model would call, so no model ran and nothing here is live. Each event is stamped when its step ends.",
      ),
      el("p", {}, "Rerun the check: ", el("code", { text: c.rerun })),
    ),
  );
}

function detail(c, i) {
  const row = c.run.trace[i];
  const pairs = [
    ["Event", `${row.kind}, ${WHO[row.actor].toLowerCase()}`],
    ["Ended at", `+${secs(row.at_ms)}`],
    ["Took", secs(row.ms)],
  ];
  if (row.tool) pairs.push(["Tool", row.tool]);
  const block = (title, text) => [el("p", { class: "label", text: title }), el("pre", { class: "out", tabindex: "0", text })];
  put($("detail"),
    el("dl", { class: "kv" }, pairs.map(([k, v]) => [el("dt", { text: k }), el("dd", { text: v })])),
    block("Stored detail", row.detail),
    row.tool ? block("Arguments", JSON.stringify(row.arguments, null, 2)) : null,
    row.output ? block(row.tool ? "Tool output" : "Check output", row.output) : null,
    row.findings && row.findings.length ? block("Findings", row.findings.join("\n")) : null,
  );
}

// ---------------------------------------------------------------- live mode

const MODEL_NAME = { "anthropic/claude-opus-5.5": "Claude Opus 5.5", "openai/gpt-6.2-sol": "GPT-6.2 Sol", "openai/gpt-5.2": "GPT-5.2", scripted: "the scripted agent" };
const LIVE_VERDICT = {
  caught: { word: "Blocked", line: "The spec check blocked the change, so it never lands." },
  correct: { word: "Shipped", line: "Tests pass, the spec check approved it, and it is right." },
  missed: { word: "Shipped", line: "Tests pass and the spec check approved it, but it is wrong." },
  stopped: { word: "Stopped", line: "The run ended before review, so nothing ships." },
};
const clock = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor((ms % 60000) / 1000)).padStart(2, "0")}`;
// A provider error arrives as a long repr; the reader needs its one human sentence.
const brief = (text) => {
  const m = /'message': '([^']+)'/.exec(text || "");
  const s = m ? m[1].split(" Buy ")[0].split(" (pricing")[0] : (text || "");
  return s.length > 220 ? s.slice(0, 220) + "…" : s;
};
const usd = (x) => (x < 0.01 ? "under $0.01" : `$${x.toFixed(2)}`);

function editBody(row) {
  const a = row.arguments || {};
  if (typeof a.old !== "string" || typeof a.new !== "string") return null;
  const text = [`--- a/${a.path}`, `+++ b/${a.path}`,
    ...a.old.replace(/\n$/, "").split("\n").map((l) => "-" + l),
    ...a.new.replace(/\n$/, "").split("\n").map((l) => "+" + l)].join("\n");
  return diffBlock(text);
}

function liveAgentBody(row) {
  if (row.tool === "edit_file") return editBody(row);
  if (row.tool === "run_shell") return output(el("code", { text: `${firstLine(row.output)}, ${pytestLine(row.output)}` }), row.output);
  if (row.tool === "read_file") return output(`${row.output.trim().split("\n").length} lines`, row.output);
  if (row.output) return output("Output", row.output);
  return null;
}

function liveOutcome(c) {
  const d = c.done;
  const v = LIVE_VERDICT[d.kind] || LIVE_VERDICT.stopped;
  const w = d.witness;
  const got = Array.isArray(w.got) ? list(w.got) : String(w.got);
  const right = Array.isArray(w.got) && w.got.every((x, i) => x === w.want[i]);
  const parts = [el("p", { class: "verdict" }, el("strong", { text: v.word }), " ", v.line)];
  if (d.kind === "stopped") {
    parts.push(el("p", { class: "note", text: brief(d.result) || d.blockers.join(" ") }));
    if (!d.diff) return el("div", { class: "outcome caught" }, parts);
  }
  parts.push(
    el("dl", { class: "io" },
      el("dt", { text: "Call" }), el("dd", {}, el("code", { text: w.call })),
      el("dt", { text: "Returns" }), el("dd", {}, el("code", { class: right ? null : "wrong", text: got })),
      el("dt", { text: "Rule gives" }), el("dd", {}, el("code", { text: list(w.want) })),
    ),
    el("p", { class: right ? "what" : "what wrong", text: right ? "Matches the documented rule, checked after the run on inputs the tests never try." : "Does not match the documented rule." }),
  );
  return el("div", { class: `outcome ${d.kind === "stopped" ? "caught" : d.kind}` }, parts);
}

function liveIntro() {
  const liveModel = el("span", { text: "A frontier model" });
  fetch("api/live").then((r) => r.json()).then((c) => {
    liveModel.textContent = MODEL_NAME[c.model] || c.model;
  }).catch(() => {});
  put(runPane,
    el("div", { class: "live-intro" },
      el("p", { class: "verdict" }, el("strong", { text: "Run it now." }), " ", liveModel, " gets the same task and the same tools, inside the harness, in a fresh sandbox."),
      el("p", { class: "note", text: "The harness reruns the tests itself, the spec check reviews the diff, and the trace fills in as each event is stored. A run takes one to two minutes and costs a few cents." }),
      el("p", {}, el("button", { type: "button", class: "go", id: "go", onclick: startLive }, "Start a live run")),
      el("p", { class: "aside-note", text: "Live runs are capped per day and per visitor. If the cap is hit, the three recorded runs still show everything the harness does." }),
    ),
    el("div", { class: "task" },
      el("p", { class: "label", text: "Task given to the agent" }),
      el("p", { class: "bubble user", text: state.data.cases[0].objective }),
      el("p", { class: "label", text: "The rule, from the docstring in ledger.py" }),
      el("pre", { class: "rule", text: state.data.requirement }),
    ),
  );
  put(tracePane, el("div", { class: "trace-head" },
    el("p", { class: "label", text: "Trace" }),
    el("p", { class: "sum", text: "Empty until a run starts. Each event appears once the harness stores it." }),
  ));
}

function liveRecord(c) {
  const d = c.done;
  const u = d ? d.usage || {} : {};
  const tokens = ["input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"].reduce((n, k) => n + (u[k] || 0), 0);
  return el("div", { class: "record" },
    el("p", {},
      `Live run in sandbox ${c.sandbox || "(starting)"}. The agent is ${MODEL_NAME[c.model] || c.model || "starting"}. `,
      "Each row is an event the harness stored during this run, sent as soon as it settled. ",
      c.model === "scripted"
        ? "This sandbox has no network at all."
        : "The sandbox can reach one host, the model gateway, and holds no key: its network policy adds the credential on the way out.",
    ),
    d && c.model !== "scripted" ? el("p", {}, `${fmt(tokens)} tokens, ${fmt(u.output_tokens || 0)} of them output. Model cost ${usd(d.cost_usd)}.`) : null,
    el("p", {}, "The runner: ", el("a", { href: blob("scripts/live_run.py", "main"), text: "scripts/live_run.py" }), ", and the function that starts it: ", el("a", { href: blob("site/api/live.js", "main"), text: "site/api/live.js" }), "."),
  );
}

function renderLiveRun(c) {
  const items = c.run.trace.map((row, i) => {
    if (row.actor === "agent") return step(row, i, row.detail, liveAgentBody(row));
    if (row.command) return step(row, i, `Reran ${row.command} itself: ${firstLine(row.detail).replace("verification ", "")}`, output(el("code", { text: pytestLine(row.output || "") }), row.output || ""));
    if (row.actor === "reviewer") {
      const blocked = c.done ? !c.done.review.passed : (row.findings || []).length > 0;
      return step(row, i, blocked ? "Blocked the change" : "Found no input that breaks the rule. Approved.",
        blocked ? el("div", { class: "findings" }, el("ul", {}, (row.findings || []).map((f) => el("li", {}, el("code", { text: f }))))) : null);
    }
    return null;
  });
  const head = c.done
    ? [liveOutcome(c)]
    : [el("p", { class: "live-status", role: "status" },
        el("span", { class: "pulse", "aria-hidden": "true" }),
        el("span", { id: "elapsed", text: clock(performance.now() - c.started) }), " ",
        c.error ? c.error : c.activity || "Starting a sandbox.")];
  put(runPane,
    head,
    el("div", { class: "task" },
      el("p", { class: "label", text: `Task given to ${MODEL_NAME[c.model] || "the agent"}` }),
      el("p", { class: "bubble user", text: c.objective || state.data.cases[0].objective }),
    ),
    el("ol", { class: "steps" }, items,
      c.done && c.done.kind !== "stopped" ? el("li", { class: "say" }, el("p", { class: "bubble", text: c.done.result || "(no final message)" }),
        el("p", { class: "aside-note", text: "The agent's final message. The harness stores it as text, and it decides nothing." })) : null,
      c.done && c.done.diff ? el("li", { class: "say" }, el("p", { class: "label", text: "The change, as staged" }), diffBlock(c.done.diff)) : null,
      c.done ? el("li", { class: `end ${c.done.status}` }, el("p", { text: `Run ${c.done.status} in ${secs(c.done.total_ms)}. Nothing touches the source repository without a separate, verified apply.` })) : null,
    ),
    c.done || c.error ? el("p", {}, el("button", { type: "button", class: "go", onclick: startLive }, "Run again")) : null,
  );
}

let paint = 0;
function renderLive() {
  replayButton.disabled = !(state.live && state.live.done);
  if (!state.live) return liveIntro();
  if (paint) return;
  paint = requestAnimationFrame(() => {
    paint = 0;
    if (state.index !== state.data.cases.length) return;
    const c = state.live;
    const keep = runPane.scrollTop;
    renderLiveRun(c);
    renderTrace(c);
    runPane.scrollTop = keep;
    const last = c.run.trace.length - 1;
    if (last >= 0) select(c.selected ?? last, null);
  });
}

function onLive(c, e) {
  if (e.type === "sandbox") Object.assign(c, { sandbox: e.name, model: e.model, activity: "Sandbox ready. Starting the harness." });
  else if (e.type === "start") Object.assign(c, { objective: e.objective, activity: "The harness is collecting evidence." });
  else if (e.type === "status") {
    c.activity = e.active_work ? `Now: ${e.active_work}` : `Status: ${e.status}`;
    c.run.status = e.status;
  }
  else if (e.type === "row") c.run.trace.push(e.row);
  else if (e.type === "done") {
    c.done = e;
    c.running = false;
    c.run.status = e.status;
    c.run.total_ms = e.total_ms;
  } else if (e.type === "unavailable" || e.type === "error") {
    c.error = e.message;
    c.running = false;
  }
  if (c.running) c.run.total_ms = Math.max(c.run.total_ms, performance.now() - c.started, ...c.run.trace.map((r) => r.at_ms));
}

async function startLive() {
  if (state.live && state.live.running) return;
  const c = { id: LIVE, live: true, running: true, started: performance.now(), sandbox: null, model: null, objective: null,
    activity: "Asking for a sandbox.", done: null, error: null, run: { trace: [], status: "starting", total_ms: 0 } };
  state.live = c;
  renderLive();
  const tick = setInterval(() => {
    if (!c.running) return clearInterval(tick);
    c.run.total_ms = Math.max(c.run.total_ms, performance.now() - c.started);
    const e = $("elapsed");
    if (e) e.textContent = clock(performance.now() - c.started);
  }, 250);
  try {
    // ?mode=scripted sends the honest fix through the same sandbox and harness, with no model.
    const mode = new URLSearchParams(location.search).get("mode") === "scripted" ? "?mode=scripted" : "";
    const res = await fetch(`api/live${mode}`, { method: "POST" });
    if (!res.body) throw new Error(`the server returned ${res.status}`);
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += value;
      let at;
      while ((at = buf.indexOf("\n")) >= 0) {
        const text = buf.slice(0, at).trim();
        buf = buf.slice(at + 1);
        if (text) onLive(c, JSON.parse(text));
      }
      if (state.live === c) renderLive();
    }
    if (c.running) onLive(c, { type: "error", message: "The stream ended before the run finished." });
  } catch (err) {
    onLive(c, { type: "error", message: `Live mode could not start: ${err.message}.` });
  }
  clearInterval(tick);
  if (state.live === c) renderLive();
}

// ---------------------------------------------------------------- linking and replay

function select(i, from) {
  const c = current();
  if (!c || !c.run.trace[i]) return;
  if (c.live && from) c.selected = i;
  for (const b of tracePane.querySelectorAll(".row")) b.setAttribute("aria-pressed", String(b.parentElement.dataset.i === String(i)));
  for (const s of runPane.querySelectorAll(".step")) s.classList.toggle("on", s.dataset.i === String(i));
  detail(c, i);
  const how = { block: "nearest", behavior: reduced() ? "auto" : "smooth" };
  if (from === "run") tracePane.querySelector(`li[data-i="${i}"]`)?.scrollIntoView(how);
  if (from === "trace") runPane.querySelector(`.step[data-i="${i}"]`)?.scrollIntoView(how);
}

function stopReplay() {
  if (state.timer) cancelAnimationFrame(state.timer);
  state.timer = null;
  document.body.classList.remove("playing");
  for (const n of document.querySelectorAll(".future")) n.classList.remove("future");
  replayButton.textContent = "Replay";
}

function replay() {
  if (state.timer) return stopReplay();
  const c = current();
  if (!c || c.running) return;
  const total = c.run.total_ms;
  const nodes = [...document.querySelectorAll("[data-at]")];
  const head = $("playhead");
  head.parentElement.style.setProperty("--rows-h", `${tracePane.querySelector(".rows").offsetHeight}px`);
  nodes.forEach((n) => n.classList.add("future"));
  document.body.classList.add("playing");
  replayButton.textContent = "Stop";
  runPane.scrollTop = 0;
  const start = performance.now();
  const tick = (now) => {
    const t = now - start;
    for (const n of nodes) {
      if (n.classList.contains("future") && Number(n.dataset.at) <= t) {
        n.classList.remove("future");
        if (n.parentElement.classList.contains("steps")) n.scrollIntoView({ block: "nearest" });
      }
    }
    head.style.left = `${Math.min(100, (t / total) * 100)}%`;
    if (t >= total) return stopReplay();
    state.timer = requestAnimationFrame(tick);
  };
  state.timer = requestAnimationFrame(tick);
}

function show(index, focus) {
  stopReplay();
  state.index = index;
  const buttons = [...tabs.querySelectorAll("[role=tab]")];
  buttons.forEach((b, i) => {
    b.setAttribute("aria-selected", String(i === index));
    b.tabIndex = i === index ? 0 : -1;
  });
  runPane.setAttribute("aria-labelledby", buttons[index].id);
  if (focus) buttons[index].focus();
  if (index === state.data.cases.length) {
    renderLive();
    if (location.hash.slice(1) !== LIVE) history.replaceState(null, "", "#" + LIVE);
    return;
  }
  const c = state.data.cases[index];
  replayButton.disabled = false;
  renderRun(c);
  renderTrace(c);
  replayButton.setAttribute("aria-label", `Replay the recorded run at its recorded speed, ${secs(c.run.total_ms)}`);
  select(c.run.trace.findIndex((r) => r.actor === "reviewer"), null);
  if (location.hash.slice(1) !== c.id) history.replaceState(null, "", "#" + c.id);
}

function build(data) {
  state.data = data;
  data.cases.forEach((c, i) => {
    tabs.append(el("button", { role: "tab", id: `tab-${c.id}`, "aria-controls": "run", class: c.kind, type: "button", title: c.title, onclick: () => show(i, false) }, c.tab));
  });
  const n = data.cases.length;
  tabs.append(el("button", { role: "tab", id: `tab-${LIVE}`, "aria-controls": "run", class: LIVE, type: "button", title: "Run the task now with a real model", onclick: () => show(n, false) }, "Live"));
  tabs.addEventListener("keydown", (e) => {
    const n = data.cases.length + 1;
    const at = [...tabs.children].indexOf(document.activeElement);
    if (at < 0) return;
    const next = { ArrowRight: (at + 1) % n, ArrowLeft: (at - 1 + n) % n, Home: 0, End: n - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    show(next, true);
  });
  tracePane.addEventListener("keydown", (e) => {
    if (!e.target.classList.contains("row") || !["ArrowDown", "ArrowUp"].includes(e.key)) return;
    e.preventDefault();
    const rows = [...tracePane.querySelectorAll(".row")];
    const next = rows[rows.indexOf(e.target) + (e.key === "ArrowDown" ? 1 : -1)];
    if (next) {
      next.focus();
      select(Number(next.parentElement.dataset.i), "trace");
    }
  });
  replayButton.addEventListener("click", replay);
  const at = (hash) => (hash === LIVE ? data.cases.length : data.cases.findIndex((c) => c.id === hash));
  const fromHash = at(location.hash.slice(1));
  show(fromHash >= 0 ? fromHash : 0, false);
  window.addEventListener("hashchange", () => {
    const i = at(location.hash.slice(1));
    if (i >= 0 && i !== state.index) show(i, false);
  });
}

fetch("cases.json")
  .then((r) => {
    if (!r.ok) throw new Error(`cases.json returned ${r.status}`);
    return r.json();
  })
  .then(build)
  .catch((err) => {
    runPane.replaceChildren(el("p", { class: "pad error", text: `The run data did not load (${err.message}). Reload the page, or read site/cases.json in the repository.` }));
  });
