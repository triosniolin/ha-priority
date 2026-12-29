/* End-to-end card tests in a real browser.
 *
 * The node harness in card_test.js stubs the DOM, so it happily passes code
 * that cannot work: it has no layout, no CSS, no real event dispatch, and no
 * stacking contexts. Every visual and interaction bug in this project has
 * escaped it - a native <select> that collapsed on Android, an ha-select that
 * registered no items, a picker that would not open on a click.
 *
 * This runs the actual card in headless Chromium and drives it with real
 * clicks. It cannot tell us how something looks, but it can tell us whether a
 * click opens a menu and whether that menu is on screen.
 *
 *   node tests/e2e_test.js
 */

const path = require("path");
const { chromium } = require("playwright");

const CARD = path.join(
  __dirname,
  "..",
  "custom_components",
  "priority",
  "frontend",
  "priority-card.js"
);

let fails = 0;
const ok = (cond, msg) => {
  if (!cond) {
    console.log("  FAIL:", msg);
    fails++;
  } else console.log("  ok:", msg);
};

// Every test shares one page, so each stub must state the level or it inherits the last one.
const HASS_STUB = `{
  states: {
    "switch.pump": { entity_id: "switch.pump", state: "off",
                     attributes: { friendly_name: "Pump" } },
    "sensor.active_overrides": { state: "0", attributes: { overrides: {}, priority_levels: {
      1: "Manual Emergency", 2: "Automatic Emergency", 3: "Manual", 4: "Automatic",
      5: "Occupancy", 6: "Peak Demand Limit", 7: "Scheduled", 8: "Default" } } },
  },
  callService: (d, s, data) => { window.__calls.push({ d, s, data }); },
  connection: {
    sendMessagePromise: async () => ({
      response: { default_priority: 8, arrays: { "switch.pump": {
        effective_priority: 3,
        slots: { "3": { service: "turn_on", data: {}, expires_at: null } },
      } } },
    }),
  },
}`;

async function makeRow(page, { wrapperStyle = "", ownLevel = 8 } = {}) {
  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div id="host" style="${wrapperStyle}"></div>
  </body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    window.__calls = [];
    const row = document.createElement("priority-row");
    document.getElementById("host").appendChild(row);
    row.hass = ${HASS_STUB.replace("default_priority: 8", `default_priority: ${ownLevel}`)};
    row.stateObj = { entity_id: "switch.pump" };
    window.__row = row;
    await new Promise((r) => setTimeout(r, 50));
  })()`);
}

// Playwright's CSS engine pierces open shadow roots on its own, so the row's
// internals address exactly like ordinary elements.
const pick = (id) => `#${id}`;

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));

  console.log("-- picker opens on a real click --");
  await makeRow(page);
  ok(!errors.length, "card loads without throwing: " + (errors[0] || "clean"));

  ok(
    (await page.textContent(pick("p-label"))).trim() === "Default",
    "closed picker shows the level name"
  );
  ok(!(await page.isVisible(pick("p-menu"))), "menu starts closed");

  await page.click(pick("p"));
  ok(await page.isVisible(pick("p-menu")), "clicking the button opens the menu");

  // Open is not enough - it has to be somewhere a person can reach.
  const box = await page.locator(pick("p-menu")).boundingBox();
  const vp = page.viewportSize();
  ok(
    box && box.width > 0 && box.height > 0,
    `menu has a real size: ${JSON.stringify(box)}`
  );
  ok(
    box && box.x >= 0 && box.y >= 0 && box.x < vp.width && box.y < vp.height,
    `menu is inside the viewport: ${JSON.stringify(box)}`
  );

  const optCount = await page.locator("#p-menu .opt").count();
  ok(optCount === 8, `every level is an option, got ${optCount}`);

  console.log("\n-- choosing a level --");
  await page.click('.opt[data-v="1"]');
  ok(
    (await page.textContent(pick("p-label"))).trim() === "Manual Emergency",
    "choosing updates the closed picker"
  );
  ok(!(await page.isVisible(pick("p-menu"))), "and closes the menu");
  ok(
    (await page.evaluate("window.__row._priority")) === 1,
    "and commits the level"
  );

  console.log("\n-- inside a transformed ancestor --");
  // The more-info dialog animates on a transform, and a transformed ancestor
  // makes position:fixed resolve against that ancestor instead of the viewport.
  // A menu that works on a bare page can vanish inside the dialog.
  await makeRow(page, { wrapperStyle: "transform: translateZ(0); width: 420px;" });
  await page.click(pick("p"));
  ok(
    await page.isVisible(pick("p-menu")),
    "menu still opens inside a transformed ancestor"
  );
  const tbox = await page.locator(pick("p-menu")).boundingBox();
  ok(
    tbox && tbox.width > 0 && tbox.height > 0,
    `menu still has a real size there: ${JSON.stringify(tbox)}`
  );

  console.log("\n-- inside a scrolling dialog body --");
  // Closer to the real more-info dialog: a fixed-height scroll container, a
  // transform on an ancestor, and enough content above the row that it has been
  // scrolled to. A transformed ancestor makes position:fixed resolve against
  // that ancestor, and the ancestor's own overflow then clips it.
  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div style="transform: translateZ(0);">
      <div id="dialog" style="height: 400px; overflow-y: auto; width: 420px;
                              border: 1px solid #ccc;">
        <div style="height: 600px;">filler above the row</div>
        <div id="host"></div>
        <div style="height: 600px;">filler below the row</div>
      </div>
    </div>
  </body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    window.__calls = [];
    const row = document.createElement("priority-row");
    document.getElementById("host").appendChild(row);
    row.hass = ${HASS_STUB};
    row.stateObj = { entity_id: "switch.pump" };
    window.__row = row;
    document.getElementById("dialog").scrollTop = 560;
    await new Promise((r) => setTimeout(r, 50));
  })()`);

  await page.click(pick("p"));
  const dbox = await page.locator(pick("p-menu")).boundingBox();
  ok(
    await page.isVisible(pick("p-menu")),
    "menu opens inside a scrolling dialog body"
  );
  ok(
    dbox && dbox.width > 0 && dbox.height > 0,
    `menu is not collapsed there: ${JSON.stringify(dbox)}`
  );
  // The real question: can a person actually click an option?
  const reachable = await page.evaluate(() => {
    const row = window.__row;
    const opt = row.shadowRoot.querySelector('.opt[data-v="1"]');
    const r = opt.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return "option has no size";
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (!hit) return "nothing at the option's centre - it is off screen";
    // Walk down through shadow roots to see what really takes the click.
    let top = hit;
    while (top && top.shadowRoot) {
      const inner = top.shadowRoot.elementFromPoint(
        r.left + r.width / 2,
        r.top + r.height / 2
      );
      if (!inner || inner === top) break;
      top = inner;
    }
    return top === opt ? "ok" : "covered by <" + top.tagName.toLowerCase() + ">";
  });
  ok(reachable === "ok", `an option is actually clickable: ${reachable}`);

  console.log("\n-- row at the bottom of a scrolled dialog --");
  // More-info lists inline, so a row at the fold would open its list out of sight.
  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div style="transform: translateZ(0);">
      <div id="dialog" style="height: 600px; overflow-y: auto; width: 420px;">
        <div style="height: 560px;">filler above the row</div>
        <div id="host"></div>
        <div style="height: 40px;"></div>
      </div>
    </div>
  </body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    const row = document.createElement("priority-row");
    document.getElementById("host").appendChild(row);
    row.hass = ${HASS_STUB};
    row.stateObj = { entity_id: "switch.pump" };
    window.__row = row;
    await new Promise((r) => setTimeout(r, 50));
  })()`);
  await page.click(pick("p"));
  await page.waitForTimeout(600);
  const fold = await page.evaluate(() => {
    const d = document.getElementById("dialog").getBoundingClientRect();
    const opts = window.__row.shadowRoot.querySelectorAll("#p-menu .opt");
    const last = opts[opts.length - 1].getBoundingClientRect();
    return { inside: last.bottom <= d.bottom + 1 && last.top >= d.top - 1, last: last.bottom, dialog: d.bottom };
  });
  ok(fold.inside, `the whole list scrolls into view on open: ${JSON.stringify(fold)}`);
  const atEnd = await page.evaluate(() => {
    const d = document.getElementById("dialog");
    return d.scrollHeight - d.clientHeight - d.scrollTop <= 1;
  });
  ok(atEnd, "all the way to the end, so the list's bottom edge is in sight");

  console.log("\n-- tall dialog: stops before the picker leaves --");
  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div style="transform: translateZ(0);">
      <div id="dialog" style="height: 400px; overflow-y: auto; width: 420px;">
        <div style="height: 360px;">filler above the row</div>
        <div id="host"></div>
        <div style="height: 900px;">long attributes section below</div>
      </div>
    </div>
  </body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    const row = document.createElement("priority-row");
    document.getElementById("host").appendChild(row);
    row.hass = ${HASS_STUB};
    row.stateObj = { entity_id: "switch.pump" };
    window.__row = row;
    await new Promise((r) => setTimeout(r, 50));
  })()`);
  await page.click(pick("p"));
  await page.waitForTimeout(600);
  const tall = await page.evaluate(() => {
    const d = document.getElementById("dialog").getBoundingClientRect();
    const b = window.__row.shadowRoot.getElementById("p").getBoundingClientRect();
    const opts = window.__row.shadowRoot.querySelectorAll("#p-menu .opt");
    const last = opts[opts.length - 1].getBoundingClientRect();
    return { button: b.top >= d.top - 1, list: last.bottom <= d.bottom + 1 };
  });
  ok(tall.button, "the picker button stays in sight");
  ok(tall.list, "and the whole list still shows");

  console.log("\n-- slotted into a shadow-root scroller, like HA's dialog --");
  await page.setContent(`<!doctype html><html><body style="margin:0"><x-dialog id="xd"></x-dialog></body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    customElements.define("x-dialog", class extends HTMLElement {
      constructor() {
        super();
        this.attachShadow({ mode: "open" }).innerHTML =
          '<div id="scroller" style="height:600px;overflow-y:auto;width:420px">' +
          '<div style="height:560px"></div><slot></slot><div style="height:40px"></div></div>';
      }
    });
    const row = document.createElement("priority-row");
    document.getElementById("xd").appendChild(row);
    row.hass = ${HASS_STUB};
    row.stateObj = { entity_id: "switch.pump" };
    window.__row = row;
    await new Promise((r) => setTimeout(r, 50));
  })()`);
  await page.click(pick("p"));
  await page.waitForTimeout(600);
  const slotted = await page.evaluate(() => {
    const sc = document.getElementById("xd").shadowRoot.getElementById("scroller");
    return sc.scrollHeight - sc.clientHeight - sc.scrollTop <= 1;
  });
  ok(slotted, "finds the scroller through the slot and scrolls it to the end");

  console.log("\n-- under constant state churn --");
  // A real house pushes a new hass object on every state change, and the row
  // repaints on each one plus once a second for the countdowns. If any of that
  // touches the picker, a click never completes: mousedown and mouseup have to
  // land on the same element.
  await makeRow(page);
  await page.evaluate(`(() => {
    window.__churn = setInterval(() => {
      window.__row.hass = ${HASS_STUB};
    }, 60);
  })()`);
  await page.click(pick("p"));
  ok(
    await page.isVisible(pick("p-menu")),
    "the picker still opens while state updates are pouring in"
  );
  await page.click('.opt[data-v="2"]');
  ok(
    (await page.evaluate("window.__row._priority")) === 2,
    "and an option can still be chosen"
  );
  await page.evaluate("clearInterval(window.__churn)");

  console.log("\n-- an unrelated scroll must not dismiss it --");
  // The menu closes on scroll so it never floats away from the button it was
  // positioned against. But a capture-phase scroll listener on window fires for
  // a scroll of anything on the page, and a real mouse click can scroll the
  // focused button into view - so the menu shut again the instant it opened.
  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div id="elsewhere" style="height:100px; overflow-y:auto; width:200px;">
      <div style="height:900px">an unrelated scrolling list</div>
    </div>
    <div id="host"></div>
  </body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    window.__calls = [];
    const row = document.createElement("priority-row");
    document.getElementById("host").appendChild(row);
    row.hass = ${HASS_STUB};
    row.stateObj = { entity_id: "switch.pump" };
    window.__row = row;
    await new Promise((r) => setTimeout(r, 50));
  })()`);
  await page.click(pick("p"));
  ok(await page.isVisible(pick("p-menu")), "menu opens");
  await page.evaluate(`(async () => {
    document.getElementById("elsewhere").scrollTop = 200;
    await new Promise((r) => setTimeout(r, 50));
  })()`);
  ok(
    await page.isVisible(pick("p-menu")),
    "menu survives a scroll of something else entirely"
  );

  console.log("\n-- floating dialog, menu flipped above it --");
  // Reported from the field: the picker works when the viewport is narrow
  // enough that HA renders more-info as a full-screen sheet, and fails when it
  // is wide enough to float the dialog over the dashboard. A floating dialog is a bounded,
  // scrolling box, and MDC animates it on a transform - which makes our
  // position:fixed menu resolve against that box and get clipped by it. The
  // menu still reports a perfectly healthy rect while being invisible.
  await page.setViewportSize({ width: 1280, height: 500 });
  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div style="transform: translateZ(0);">
      <div id="dialog" style="position:fixed; left:100px; top:300px; width:420px;
                              height:180px; overflow:auto; background:#fff;
                              border:1px solid #ccc;">
        <div id="host"></div>
        <div style="height:600px">filler below</div>
      </div>
    </div>
  </body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    window.__calls = [];
    const row = document.createElement("priority-row");
    document.getElementById("host").appendChild(row);
    row.hass = ${HASS_STUB};
    row.stateObj = { entity_id: "switch.pump" };
    window.__row = row;
    await new Promise((r) => setTimeout(r, 50));
  })()`);
  await page.click(pick("p"));
  const fbox = await page.locator(pick("p-menu")).boundingBox();
  ok(
    await page.isVisible(pick("p-menu")),
    `menu reports itself open and laid out: ${JSON.stringify(fbox)}`
  );
  // The honest test: is a pixel of it actually on screen and hittable?
  const hittable = await page.evaluate(() => {
    const opt = window.__row.shadowRoot.querySelector('.opt[data-v="1"]');
    const r = opt.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return "option has no size";
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return "off screen";
    let top = document.elementFromPoint(x, y);
    if (!top) return "nothing there";
    while (top && top.shadowRoot) {
      const inner = top.shadowRoot.elementFromPoint(x, y);
      if (!inner || inner === top) break;
      top = inner;
    }
    return top === opt ? "ok" : "clipped away - hit <" + top.tagName.toLowerCase() + ">";
  });
  ok(hittable === "ok", `an option is really on screen and clickable: ${hittable}`);
  await page.setViewportSize({ width: 1280, height: 900 });

  console.log("\n-- the button toggles the list --");
  await makeRow(page);
  await page.click(pick("p"));
  ok(await page.isVisible(pick("p-menu")), "opens");
  await page.click(pick("p"));
  ok(!(await page.isVisible(pick("p-menu"))), "and a second click closes it");

  console.log("\n-- Release all puts the picker back to Default --");
  await makeRow(page);
  await page.click(pick("p"));
  await page.click('.opt[data-v="3"]');
  ok(
    (await page.textContent(pick("p-label"))).trim() === "Manual",
    "armed at Manual first"
  );
  await page.click("#rel");
  ok(
    (await page.evaluate("window.__calls.map((c) => c.s)")).includes("relinquish_all"),
    "the click calls relinquish_all"
  );
  ok(
    (await page.textContent(pick("p-label"))).trim() === "Default",
    "and the picker reads Default again"
  );
  ok(await page.isDisabled(pick("t")), "with the duration picker disabled");

  console.log("\n-- a user whose own level is Manual --");
  await makeRow(page, { ownLevel: 3 });
  const lastSent = () => page.evaluate(`(() => {
    window.__row.hass.callService("switch", "turn_on", { entity_id: "switch.pump" });
    return window.__calls[window.__calls.length - 1].data;
  })()`);
  ok((await page.textContent(pick("p-label"))).trim() === "Manual", "the picker opens on it");
  ok(!(await page.isDisabled(pick("t"))), "with the duration picker enabled");
  ok((await lastSent()).priority === undefined, "and the next command is left alone");
  await page.click(pick("p"));
  await page.click('.opt[data-v="8"]');
  ok((await lastSent()).priority === 8, "clicking Default sends it");
  ok(await page.isDisabled(pick("t")), "with the duration picker disabled");

  console.log("\n-- control card pickers --");
  // The control card renders into light DOM inside a masonry column, so it has
  // its own set of ways to go wrong, and its own inline pickers.
  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div id="host" style="width: 420px;"></div>
  </body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    window.__calls = [];
    const card = document.createElement("priority-control-card");
    card.setConfig({ entities: ["switch.pump"], default_priority: 8, default_ttl: 0 });
    document.getElementById("host").appendChild(card);
    card.hass = ${HASS_STUB};
    window.__card = card;
    await new Promise((r) => setTimeout(r, 50));
  })()`);

  ok(
    !(await page.isVisible('[data-menu="p"]')),
    "control card list starts closed"
  );
  await page.click('[data-pick="p"]');
  ok(await page.isVisible('[data-menu="p"]'), "clicking opens it");

  const cbox = await page.locator('[data-menu="p"]').boundingBox();
  ok(
    cbox && cbox.width > 0 && cbox.height > 0,
    `control card list is laid out: ${JSON.stringify(cbox)}`
  );
  const creach = await page.evaluate(() => {
    const opt = document.querySelector('[data-menu="p"] .opt[data-v="1"]');
    const r = opt.getBoundingClientRect();
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return "off screen";
    let top = document.elementFromPoint(x, y);
    while (top && top.shadowRoot) {
      const inner = top.shadowRoot.elementFromPoint(x, y);
      if (!inner || inner === top) break;
      top = inner;
    }
    return top === opt ? "ok" : "covered by <" + top.tagName.toLowerCase() + ">";
  });
  ok(creach === "ok", `an option is on screen and clickable: ${creach}`);

  await page.click('[data-menu="p"] .opt[data-v="1"]');
  ok(
    (await page.evaluate("window.__card._priority")) === 1,
    "choosing commits the level"
  );
  ok(!(await page.isVisible('[data-menu="p"]')), "and closes the list");
  ok(
    (await page.textContent('[data-label="p"]')).trim() === "1 - Manual Emergency",
    "and the button shows it"
  );

  // Opening one must not leave the other open underneath.
  await page.click('[data-pick="p"]');
  await page.click('[data-pick="t"]');
  ok(
    !(await page.isVisible('[data-menu="p"]')) &&
      (await page.isVisible('[data-menu="t"]')),
    "opening one list closes the other"
  );

  // The command has to carry what the pickers say.
  await page.click('[data-menu="t"] .opt[data-v="1800"]');
  await page.click('text=On');
  const call = await page.evaluate("window.__calls[window.__calls.length - 1]");
  ok(
    call && call.d === "switch" && call.s === "turn_on",
    `commands the entity: ${JSON.stringify(call)}`
  );
  ok(call && call.data.priority === 1, "at the chosen level");
  ok(call && call.data.priority_ttl === 1800, "with the chosen lease");

  console.log("\n-- tile card feature, compact --");
  // A tile card can be half a column, about 230px, and the sections grid gives
  // it a fixed height. Two things therefore must hold: the pickers fit on one
  // line, and opening a list does not make the row taller. Getting either wrong
  // paints the row straight through the bottom edge of the tile.
  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div id="tile" style="width: 230px;"></div>
  </body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    window.__calls = [];
    const row = document.createElement("priority-row");
    row.setAttribute("compact", "");
    document.getElementById("tile").appendChild(row);
    row.hass = ${HASS_STUB};
    row.stateObj = { entity_id: "switch.pump" };
    window.__row = row;
    await new Promise((r) => setTimeout(r, 60));
  })()`);

  const compact = await page.evaluate(() => {
    const row = window.__row;
    const picks = [...row.shadowRoot.querySelectorAll(".pick")];
    const tops = [...new Set(picks.map((c) => Math.round(c.getBoundingClientRect().top)))];
    return { lines: tops.length, height: Math.round(row.getBoundingClientRect().height) };
  });
  ok(compact.lines === 1, `both pickers sit on one line, got ${compact.lines}`);
  // HA gives each feature exactly one grid row (56px + 8px gap) and no way to ask for more.
  ok(compact.height <= 64, `compact row fits one tile grid row: ${compact.height} <= 64`);
  const status = await page.evaluate(() => ({
    text: window.__row.shadowRoot.getElementById("hint").textContent,
    rel: !window.__row.shadowRoot.getElementById("tile-rel").hidden,
    slots: getComputedStyle(window.__row.shadowRoot.getElementById("slots")).display,
  }));
  ok(status.text.startsWith("Manual"), `held: the status line names the winner: ${status.text}`);
  ok(status.rel, "with a Release on the same line");
  ok(status.slots === "none", "and no per-level list, which would spill out of the tile");

  const states = await page.evaluate(async () => {
    const row = window.__row;
    const h = () => Math.round(row.getBoundingClientRect().height);
    const held = h();
    row._array = { effective_priority: null, slots: {} };
    row._paintStatus();
    const empty = h();
    const emptyText = row.shadowRoot.getElementById("hint").textContent;
    row._array = { effective_priority: 8, slots: { "8": { service: "turn_on", data: {} } } };
    row._paintStatus();
    const dflt = h();
    row._priority = 3;
    row._select(3, 0);
    row._paintStatus();
    const armed = h();
    const armedText = row.shadowRoot.getElementById("hint").textContent;
    row._priority = 8;
    row._select(8, 0);
    row._array = { effective_priority: 3, slots: { "3": { service: "turn_on", data: {} } } };
    row._paintStatus();
    return { held, empty, dflt, armed, emptyText, armedText };
  });
  ok(
    new Set([states.held, states.empty, states.dflt, states.armed]).size === 1,
    `the row is one height whatever it shows: ${JSON.stringify(states)}`
  );
  ok(states.emptyText.startsWith("Normal"), "nothing held reads as normal behaviour");
  ok(states.armedText.includes("Manual"), "armed, the line says what the next tap does");
  await page.evaluate(() => { window.__calls.length = 0; });
  await page.click("#tile-rel");
  const relCall = await page.evaluate(() => window.__calls[0]);
  ok(
    relCall && relCall.s === "relinquish" && relCall.data.priority === 3,
    `the status line's Release clears the winning level: ${JSON.stringify(relCall)}`
  );

  const openedHeight = await page.evaluate(async () => {
    window.__row.shadowRoot.querySelector(".pick").click();
    await new Promise((r) => setTimeout(r, 50));
    return Math.round(window.__row.getBoundingClientRect().height);
  });
  ok(
    openedHeight === compact.height,
    `opening a list does not grow the tile row: ${compact.height} -> ${openedHeight}`
  );
  const treach = await page.evaluate(() => {
    const opt = window.__row.shadowRoot.querySelector('.opt[data-v="1"]');
    const r = opt.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) return "option has no size";
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    let top = document.elementFromPoint(x, y);
    while (top && top.shadowRoot) {
      const inner = top.shadowRoot.elementFromPoint(x, y);
      if (!inner || inner === top) break;
      top = inner;
    }
    return top === opt ? "ok" : "covered by <" + top.tagName.toLowerCase() + ">";
  });
  ok(treach === "ok", `an option is reachable over the tile: ${treach}`);

  console.log("\n-- control card in a sections grid --");
  // In a sections view HA gives each card a computed row span and an ha-card
  // of height:100%. A list that grows the card does not get more
  // room, it just spills out the bottom. So the list overlays instead, and the
  // card's own height must not budge when it opens.
  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div id="cell" style="height: 260px; width: 420px; overflow: visible;">
      <div id="host" style="height: 100%;"></div>
    </div>
    <div id="below" style="height: 40px; background: #eee;">what is underneath</div>
  </body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    window.__calls = [];
    const card = document.createElement("priority-control-card");
    card.setConfig({ entities: ["switch.pump"], default_priority: 8, default_ttl: 0 });
    document.getElementById("host").appendChild(card);
    card.hass = ${HASS_STUB};
    window.__card = card;
    await new Promise((r) => setTimeout(r, 50));
  })()`);

  const heightBefore = await page.evaluate(
    "document.querySelector('priority-control-card').getBoundingClientRect().height"
  );
  await page.click('[data-pick="t"]');
  const heightAfter = await page.evaluate(
    "document.querySelector('priority-control-card').getBoundingClientRect().height"
  );
  ok(
    Math.abs(heightAfter - heightBefore) < 1,
    `opening the list does not change the card height: ${heightBefore} -> ${heightAfter}`
  );

  const lreach = await page.evaluate(() => {
    const opt = document.querySelector('[data-menu="t"] .opt[data-v="1800"]');
    const r = opt.getBoundingClientRect();
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (r.width === 0 || r.height === 0) return "option has no size";
    if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) return "off screen";
    let top = document.elementFromPoint(x, y);
    while (top && top.shadowRoot) {
      const inner = top.shadowRoot.elementFromPoint(x, y);
      if (!inner || inner === top) break;
      top = inner;
    }
    return top === opt ? "ok" : "clipped or covered - hit <" + top.tagName.toLowerCase() + ">";
  });
  ok(lreach === "ok", `the lease list is reachable over the card: ${lreach}`);

  // It floats over the rows, so it has to go away when you tap elsewhere -
  // including elsewhere inside this same card, which is exactly where the rows
  // it is covering are.
  await page.click("#below");
  ok(
    !(await page.isVisible('[data-menu="t"]')),
    "a click outside the card closes the list"
  );
  await page.click('[data-pick="t"]');
  ok(await page.isVisible('[data-menu="t"]'), "reopens");
  await page.click(".note");
  ok(
    !(await page.isVisible('[data-menu="t"]')),
    "a click elsewhere inside the card closes it too"
  );

  console.log("\n-- merge toggle --");
  const LIGHT_STUB = HASS_STUB.replace(
    '"switch.pump": { entity_id: "switch.pump", state: "off",',
    '"light.porch": { entity_id: "light.porch", state: "on", attributes: { friendly_name: "Porch" } },\n    "switch.pump": { entity_id: "switch.pump", state: "off",'
  ).replace("overrides: {}, priority_levels: {", 'overrides: {}, merge_down: false, merge_services: { light: ["turn_on"] }, priority_levels: {');

  const mergeRow = async (width, compact) => {
    await page.setContent(`<!doctype html><html><body style="margin:0">
      <div id="host" style="width: ${width}px;"></div></body></html>`);
    await page.addScriptTag({ path: CARD });
    await page.evaluate(`(async () => {
      window.__calls = [];
      const row = document.createElement("priority-row");
      if (${compact}) row.setAttribute("compact", "");
      document.getElementById("host").appendChild(row);
      row.hass = ${LIGHT_STUB};
      row.stateObj = { entity_id: "light.porch" };
      window.__row = row;
      await new Promise((r) => setTimeout(r, 50));
    })()`);
  };

  await mergeRow(420, false);
  ok(await page.isVisible("#m"), "a light's row shows the toggle");
  ok(await page.isDisabled("#m"), "disabled at Default");
  await page.click(pick("p"));
  await page.click('.opt[data-v="3"]');
  ok(!(await page.isDisabled("#m")), "enabled once a level is picked");
  await page.click("#m");
  ok((await page.getAttribute("#m", "aria-pressed")) === "true", "a real click turns it on");
  await page.evaluate(`window.__row.hass.callService("light", "turn_on", { entity_id: "light.porch" })`);
  const sent = await page.evaluate("window.__calls[window.__calls.length - 1].data");
  ok(sent.priority === 3 && sent.priority_merge === true, `the next command carries it: ${JSON.stringify(sent)}`);

  await mergeRow(230, true);
  const fit = await page.evaluate(() => {
    const row = window.__row;
    const host = document.getElementById("host").getBoundingClientRect();
    const m = row.shadowRoot.getElementById("m").getBoundingClientRect();
    return m.width > 0 && m.right <= host.right + 0.5 && m.left >= host.left - 0.5;
  });
  ok(fit, "on a 230px tile the toggle fits inside the tile");

  await page.setContent(`<!doctype html><html><body style="margin:0">
    <div id="host" style="width: 420px;"></div></body></html>`);
  await page.addScriptTag({ path: CARD });
  await page.evaluate(`(async () => {
    window.__calls = [];
    const card = document.createElement("priority-control-card");
    card.setConfig({ entities: ["light.porch"], default_priority: 3 });
    document.getElementById("host").appendChild(card);
    card.hass = ${LIGHT_STUB};
    window.__card = card;
    await new Promise((r) => setTimeout(r, 50));
  })()`);
  ok(await page.isVisible("[data-merge]"), "the control card shows it for a light");
  await page.click("[data-merge]");
  ok((await page.getAttribute("[data-merge]", "aria-pressed")) === "true", "and a real click turns it on");

  await browser.close();
  console.log(fails ? `\n${fails} FAILURES` : "\nall e2e checks passed");
  process.exit(fails ? 1 : 0);
})();
