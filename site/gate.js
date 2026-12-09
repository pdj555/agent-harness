// Live runs are invite-only. This adds the visitor's access code to every POST
// to this site's /api/, and asks for a code the first time the server says 401.
// A shared link can carry the code after the hash (#code=...), which never
// reaches the server's logs: it is saved in this browser and dropped from the URL.
"use strict";

(() => {
  const KEY = "access-code";
  const store = {
    get: () => { try { return localStorage.getItem(KEY); } catch { return null; } },
    set: (v) => { try { v ? localStorage.setItem(KEY, v) : localStorage.removeItem(KEY); } catch {} },
  };

  const found = /(?:^#|&)code=([^&]*)/.exec(location.hash);
  if (found) {
    store.set(decodeURIComponent(found[1]).trim());
    const rest = location.hash.replace(/(^#|&)code=[^&]*/, "$1").replace(/^#&/, "#").replace(/^#$/, "");
    history.replaceState(null, "", location.pathname + location.search + rest);
  }

  let dialog = null;
  function ask(retry) {
    if (!dialog) {
      dialog = document.createElement("dialog");
      dialog.className = "gate-dialog";
      dialog.setAttribute("aria-labelledby", "gate-title");
      dialog.innerHTML =
        '<form method="dialog">' +
        '<p class="gate-title" id="gate-title">Live runs are invite-only.</p>' +
        '<p class="gate-note">Enter your code. It stays in this browser.</p>' +
        '<label class="sr" for="gate-code">Access code</label>' +
        '<input id="gate-code" name="code" autocomplete="off" autocapitalize="off" spellcheck="false" required>' +
        '<p class="gate-error" role="alert"></p>' +
        '<div class="gate-actions"><button type="button" value="" class="gate-cancel">Not now</button><button value="ok">Unlock</button></div>' +
        "</form>";
      document.body.append(dialog);
      dialog.querySelector(".gate-cancel").addEventListener("click", () => dialog.close(""));
    }
    const input = dialog.querySelector("input");
    dialog.querySelector(".gate-error").textContent = retry ? "That code didn't work. Check it and try again." : "";
    input.value = "";
    dialog.returnValue = "";
    dialog.showModal();
    input.focus();
    return new Promise((resolve) => {
      dialog.addEventListener("close", () => resolve(dialog.returnValue === "ok" ? input.value.trim() : ""), { once: true });
    });
  }

  const native = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    const method = (init.method || (typeof input === "string" ? "GET" : input.method) || "GET").toUpperCase();
    if (url.origin !== location.origin || !url.pathname.startsWith("/api/") || method !== "POST") return native(input, init);
    let retry = false;
    for (;;) {
      const headers = new Headers(init.headers || {});
      const code = store.get();
      if (code) headers.set("x-access-code", code);
      const res = await native(input, { ...init, headers });
      if (res.status !== 401) return res;
      if (code) { store.set(null); retry = true; }
      const entered = await ask(retry);
      if (!entered) return res;
      store.set(entered);
    }
  };
})();
