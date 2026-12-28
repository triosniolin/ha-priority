/* Minimal DOM stub: no layout, CSS or real events; clicking and positioning belong in e2e. */

const registry = {};
const made = [];

class El {
  constructor(tag) {
    this.tagName = tag;
    this.children = [];
    this._html = "";
    this.style = { textContent: "" };
    this.className = "";
  }
  set innerHTML(v) {
    this._html = String(v);
    // New markup means new nodes; the old stubs no longer correspond to it.
    this._findCache = {};
  }
  get innerHTML() {
    return this._html;
  }
  appendChild(c) {
    this.children.push(c);
    return c;
  }
  querySelector(sel) {
    return this._find(sel)[0] || null;
  }
  querySelectorAll(sel) {
    return this._find(sel);
  }
  _find(sel) {
    const attr = /\[([a-z-]+)(?:="([^"]*)")?\]/.exec(sel);
    const out = [];
    const re = attr
      ? new RegExp(`${attr[1]}="([^"]*)"`, "g")
      : new RegExp(`id="${(sel || "").replace("#", "")}"`, "g");
    // Memoised: a real querySelectorAll returns the same nodes, so handlers must stick.
    this._findCache = this._findCache || {};
    let m;
    while ((m = re.exec(this._html))) {
      // `[data-menu="t"]` must not match data-menu="p", or a test drives the wrong control.
      if (attr && attr[2] !== undefined && m[1] !== attr[2]) continue;
      const key = `${attr ? attr[1] : "id"}=${m[1]}`;
      let stub = this._findCache[key];
      if (!stub) {
        stub = new El("stub");
        stub._attrs = { [attr ? attr[1] : "id"]: m[1] };
        stub.getAttribute = (k) => {
          const mm = new RegExp(`${k}="([^"]*)"`).exec(this._html);
          return stub._attrs[k] !== undefined ? stub._attrs[k] : mm && mm[1];
        };
        this._findCache[key] = stub;
      }
      out.push(stub);
    }
    return out;
  }
  dispatchEvent() {}
  attachShadow() {
    this.shadowRoot = new El("shadow-root");
    this.shadowRoot._byId = {};
    this.shadowRoot.getElementById = (id) => {
      if (!new RegExp(`id="${id}"`).test(this.shadowRoot.innerHTML)) return null;
      if (!this.shadowRoot._byId[id]) {
        const e = new El("stub#" + id);
        e.id = id;
        e.dataset = {};
        e.textContent = "";
        e.disabled = false;
        e.hidden = true;
        e.style = {};
        // Carry inner markup up to the matching close tag; valid only for tags that never self-nest.
        const html = this.shadowRoot.innerHTML;
        const open = new RegExp(
          `<([a-z][a-z0-9-]*)[^>]*\\bid="${id}"[^>]*>`,
          "i"
        ).exec(html);
        if (open) {
          const start = open.index + open[0].length;
          const end = html.indexOf(`</${open[1]}>`, start);
          if (end !== -1) e._html = html.slice(start, end);
        }
        this.shadowRoot._byId[id] = e;
      }
      return this.shadowRoot._byId[id];
    };
    return this.shadowRoot;
  }
  remove() {
    this._removed = true;
  }
  setAttribute(k, v) {
    (this._attrs = this._attrs || {})[k] = v;
  }
}

global.HTMLElement = El;
global.CustomEvent = class {
  constructor(t, o) {
    Object.assign(this, o, { type: t });
  }
};
global.document = { createElement: (t) => new El(t) };
global.window = {
  customCards: [],
  setInterval: () => 1,
  clearInterval: () => {},
  setTimeout: (fn, ms) => setTimeout(fn, ms),
};
global.customElements = {
  define: (n, c) => {
    registry[n] = c;
    made.push(n);
  },
  get: (n) => registry[n],
};
// In a browser window.customElements is the bare global; the more-info patch checks the former.
global.window.customElements = global.customElements;
global.console.info = () => {};

require(require("path").join(__dirname, "..", "custom_components", "priority", "frontend", "priority-card.js"));

// What the backend publishes with no renames; the card holds no copy of its own.
const LEVEL_NAMES = {
  1: "Manual Emergency",
  2: "Automatic Emergency",
  3: "Manual",
  4: "Automatic",
  5: "Occupancy",
  6: "Peak Demand Limit",
  7: "Scheduled",
  8: "Default",
};

const calls = [];
const hass = {
  states: {
    "sensor.active_overrides": {
      state: "1",
      attributes: {
        priority_levels: LEVEL_NAMES,
        overrides: {
          "light.living_room": {
            priority: 1,
            priority_name: "Manual Emergency",
            service: "light.turn_on",
            friendly_name: "Living room light",
            written_by: "user:abc",
            expires_at: new Date(Date.now() + 95000 + 2000).toISOString(),
          },
        },
      },
    },
    "light.living_room": {
      state: "on",
      attributes: { friendly_name: "Living room light" },
    },
    "cover.garage": { state: "closed", attributes: { friendly_name: "Garage" } },
    "lock.front": { state: "locked", attributes: { friendly_name: "Front" } },
  },
  callService: (d, s, data) => calls.push({ d, s, data }),
};

let fails = 0;
const ok = (cond, msg) => {
  if (!cond) {
    console.log("  FAIL:", msg);
    fails++;
  } else console.log("  ok:", msg);
};

console.log("registered:", made.join(", "));
ok(made.includes("priority-overrides-card"), "overrides card registered");
ok(made.includes("priority-control-card"), "control card registered");
ok(window.customCards.length === 2, "both cards in the picker");

console.log("\n-- overrides card --");
const oc = new registry["priority-overrides-card"]();
oc.setConfig({});
oc.hass = hass;
const ocHtml = oc._body.innerHTML;
ok(ocHtml.includes("Living room light"), "renders the entity name");
ok(ocHtml.includes("Manual Emergency"), "renders the level");
ok(/releases in 1m/.test(ocHtml), "counts the lease down: " + /releases in [^<]*/.exec(ocHtml)[0]);
oc._relinquish("light.living_room", 1);
ok(
  calls.length === 1 && calls[0].s === "relinquish" && calls[0].data.priority === 1,
  "release calls priority.relinquish with the right level"
);

console.log("\n-- overrides card: names are text, not markup --");
const evilHass = {
  states: {
    "sensor.active_overrides": {
      state: "1",
      attributes: {
        overrides: {
          "light.porch": {
            priority: 3,
            priority_name: "Manual",
            service: "light.turn_on",
            friendly_name: '<img src=x onerror="alert(1)">',
            written_by: "user:<b>x</b>",
          },
        },
      },
    },
  },
  callService: () => {},
};
const evil = new registry["priority-overrides-card"]();
evil.setConfig({});
evil.hass = evilHass;
ok(!evil._body.innerHTML.includes("<img"), "a friendly name cannot inject markup");
ok(evil._body.innerHTML.includes("&lt;img"), "and still shows up, escaped");
ok(!evil._body.innerHTML.includes("<b>"), "nor can written_by");

console.log("\n-- overrides card: more than one level on one entity --");
const multiHass = {
  states: {
    "sensor.active_overrides": {
      state: "1",
      attributes: {
        overrides: {
          "switch.pump": {
            priority: 3,
            priority_name: "Manual",
            service: "switch.turn_on",
            friendly_name: "Pump",
            written_by: "user:Ada",
            expires_at: null,
            levels: {
              3: {
                priority_name: "Manual",
                service: "switch.turn_on",
                written_by: "user:Ada",
                expires_at: null,
              },
              4: {
                priority_name: "Automatic",
                service: "switch.turn_on",
                written_by: "automation.dusk",
                expires_at: null,
              },
            },
          },
        },
      },
    },
  },
  callService: (d, s, data) => calls.push({ d, s, data }),
};
const ocMulti = new registry["priority-overrides-card"]();
ocMulti.setConfig({});
ocMulti.hass = multiHass;
const multiHtml = ocMulti._body.innerHTML;
ok(
  (multiHtml.match(/class="row/g) || []).length === 2,
  "renders one row per held level"
);
ok(
  multiHtml.includes("Manual") && multiHtml.includes("Automatic"),
  "shows both levels, not just the winner"
);
ok(
  (multiHtml.match(/Pump/g) || []).length === 1,
  "entity name appears once, as the group heading"
);
ok(multiHtml.includes(" · driving"), "marks which level is in control");
ok(
  multiHtml.includes("automation.dusk"),
  "attributes the level the automation set"
);
ok(
  /data-release="switch.pump" data-priority="4"/.test(multiHtml),
  "the level underneath has its own Release button"
);

console.log("\n-- control card --");
// Kept in step with TTL_PRESETS in the card without importing it.
const TTL_COUNT = 8;
const cc = new registry["priority-control-card"]();
cc.setConfig({ entities: ["light.living_room", "cover.garage", "lock.front"] });
cc.hass = hass;
ok(cc._controls.innerHTML.includes("1 - Manual Emergency"), "priority dropdown populated");
ok(cc._controls.innerHTML.includes("30 minutes"), "lease presets populated");
ok(!cc._controls.innerHTML.includes("<select"), "control card uses no native select");
ok(
  (cc._controls.innerHTML.match(/data-v="/g) || []).length === 8 + TTL_COUNT,
  "every level and every lease preset is an option button"
);
// Light DOM: two of these cards on one dashboard must not fight over ids.
ok(
  !/id="[pt]"/.test(cc._controls.innerHTML),
  "controls are addressed by data attribute, not by id"
);
ok(cc._rows.innerHTML.includes("Manual Emergency"), "shows the held badge");
ok(cc._rows.innerHTML.includes(">Open<"), "cover uses Open, not On");
ok(cc._rows.innerHTML.includes(">Unlock<"), "lock uses Unlock, not Off");

calls.length = 0;
cc._priority = 1;
cc._ttl = 1800;
cc._command("light.living_room", "on");
ok(
  calls[0].d === "light" && calls[0].s === "turn_on",
  "light on -> light.turn_on"
);
ok(calls[0].data.priority === 1, "sends the chosen priority");
ok(calls[0].data.priority_ttl === 1800, "sends the chosen lease");

calls.length = 0;
cc._command("cover.garage", "off");
ok(calls[0].s === "close_cover", "cover off -> close_cover");

calls.length = 0;
cc._command("lock.front", "on");
ok(calls[0].s === "lock", "lock on -> lock");

calls.length = 0;
cc._priority = 8;
cc._ttl = 1800;
cc._command("light.living_room", "on");
ok(
  calls[0].data.priority_ttl === undefined,
  "no lease sent at Default (the integration rejects it)"
);

let threw = false;
try {
  new registry["priority-control-card"]().setConfig({});
} catch (e) {
  threw = true;
}
ok(threw, "config without entities is rejected with a clear error");


console.log("\n-- tile feature --");
const Feat = registry["priority-feature"];
ok(!!Feat, "priority-feature registered");
ok(
  window.customCardFeatures && window.customCardFeatures.length === 1,
  "feature offered to the tile card"
);
ok(
  Feat.isSupported({ entity_id: "switch.pump" }) &&
    Feat.isSupported({ entity_id: "cover.garage" }) &&
    Feat.isSupported({ entity_id: "input_boolean.guest_mode" }) &&
    Feat.isSupported({ entity_id: "light.living_room" }),
  "supported across every arbitrated domain, not just light"
);
ok(
  !Feat.isSupported({ entity_id: "sensor.temperature" }) &&
    !Feat.isSupported({ entity_id: "binary_sensor.door" }),
  "not offered on domains that cannot be commanded"
);
ok(!Feat.isSupported(undefined), "undefined stateObj handled");

const feat = new Feat();
feat.setConfig({});
feat.hass = hass;
feat.stateObj = { entity_id: "switch.pump" };

ok(!!feat._root, "feature mounts into its own shadow root");
ok(
  feat._root &&
    feat._root.children.some(
      (c) => c.tagName === "style" && /height: auto !important/.test(c.textContent)
    ),
  "feature opts out of the fixed tile-feature height, so the array is not painted outside the card"
);
ok(
  feat._row && feat._row.tagName === "priority-row",
  "feature mounts a priority-row"
);
ok(
  feat._row._attrs && feat._row._attrs.compact !== undefined,
  "row is marked compact, so the slot columns fit a tile"
);

const featChildren = feat._root.children.length;
feat.hass = { ...hass };
feat.hass = { ...hass };
ok(
  feat._root.children.length === featChildren,
  "repeated hass updates do NOT mount a second row"
);

feat.stateObj = { entity_id: "sensor.temperature" };
ok(feat._row === null, "feature clears itself when moved to an unsupported entity");

console.log("\n-- shared row (pickers are modifiers, not commands) --");
const Row = registry["priority-row"];
ok(!!Row, "priority-row registered");

const mkRow = (entityId, array) => {
  const r = new Row();
  r._hass = hass;
  r._stateObj = { entity_id: entityId };
  r._array = array || null;
  r._build();
  return r;
};

let r = mkRow("switch.pump");
ok(r.shadowRoot.innerHTML.includes("Manual Emergency"), "renders the levels");
ok(
  !/id="on"|id="off"/.test(r.shadowRoot.innerHTML),
  "row offers NO command buttons - the stock controls do the commanding"
);
ok(
  r.shadowRoot.getElementById("hint").textContent.includes("Normal behaviour"),
  "defaults to Default with a plain-English hint"
);
ok(r.shadowRoot.getElementById("t").disabled === true, "lease disabled at Default");

const before = r.shadowRoot.innerHTML;
r.hass = { ...hass };
r.hass = { ...hass };
r.hass = { ...hass };
ok(
  r.shadowRoot.innerHTML === before,
  "repeated hass updates do NOT rebuild the DOM (this is what collapsed the dropdowns)"
);
ok(r._built === true, "row stays built across hass updates");

r._priority = 1;
r._paintStatus();
ok(
  r.shadowRoot.getElementById("hint").textContent.includes("Manual Emergency"),
  "hint updates by text, not by rebuild"
);
ok(r.shadowRoot.getElementById("t").disabled === false, "lease enabled once armed");

r = mkRow("sensor.temperature");
ok(r.shadowRoot.innerHTML === "", "non-arbitrated domain renders nothing");

console.log("\n-- full priority tree --");
const tree = {
  effective_priority: 1,
  slots: {
    "1": {
      domain: "light",
      service: "turn_on",
      data: {},
      // +30s: an exact boundary floors to 23 as soon as any time elapses.
      expires_at: new Date(Date.now() + 24 * 60000 + 30000).toISOString(),
    },
    "4": {
      domain: "light",
      service: "turn_off",
      data: {},
      expires_at: new Date(Date.now() + 3600000 + 30000).toISOString(),
    },
    "8": { domain: "light", service: "turn_on", data: {}, expires_at: null },
  },
};
r = mkRow("light.living_room", tree);
r._paintSlots();
const slotsHtml = r.shadowRoot.getElementById("slots").innerHTML;
ok(
  slotsHtml.includes("Manual Emergency") && slotsHtml.includes("Automatic"),
  "levels shown by NAME, not as PRI n"
);
ok(!/PRI \d/.test(slotsHtml), "no bare priority numbers left in the tree");
ok(slotsHtml.includes("Default"), "shows the Default slot too");
ok(/Manual Emergency[\s\S]*?ON/.test(slotsHtml), "Manual Emergency reads ON");
ok(/>Automatic<[\s\S]*?OFF/.test(slotsHtml), "Automatic reads OFF");
ok(slotsHtml.includes("24m left"), "counts down its lease: 24m left");
ok(slotsHtml.includes("1h 0m left"), "second lease counts down too");
ok(/class="slot win"/.test(slotsHtml), "the winning slot is marked");
ok(
  (slotsHtml.match(/class="slot/g) || []).length === 3,
  "empty levels omitted, occupied ones all shown"
);

console.log("\n-- per-level release --");
ok(
  (slotsHtml.match(/data-rel-p=/g) || []).length === 2,
  "a Release button on each override level"
);
ok(
  /data-rel-p="1"/.test(slotsHtml) && /data-rel-p="4"/.test(slotsHtml),
  "buttons carry the level they release"
);
ok(
  !/data-rel-p="8"/.test(slotsHtml),
  "no Release on Default - nothing underneath for it to fall back to"
);

calls.length = 0;
r._releaseOne(4);
ok(
  calls[0].d === "priority" &&
    calls[0].s === "relinquish" &&
    calls[0].data.priority === 4 &&
    calls[0].data.entity_id === "light.living_room",
  "releasing one level calls relinquish for exactly that level"
);
ok(calls[0].s !== "relinquish_all", "and does NOT clear the others");

r._array = { effective_priority: 1, slots: tree.slots };
r._paintStatus();
ok(
  r.shadowRoot.getElementById("rel-wrap").innerHTML.includes("Release all"),
  'the array-wide button reads "Release all", since relinquish_all is what it calls'
);
calls.length = 0;
r._release();
ok(calls[0].s === "relinquish_all", "and it really does call relinquish_all");

console.log("\n-- Release all disarms the row (#3) --");
r._array = { effective_priority: 3, slots: tree.slots };
r._priority = 3;
r._ttl = 3600;
r._select(3, 3600);
const RSEL = window.__priorityInternals.selections;
ok(RSEL.has("light.living_room"), "armed at Manual before the release");
r._release();
ok(r._priority === 8 && r._ttl === 0, "Release all resets the pickers to Default, no lease");
ok(
  !RSEL.has("light.living_room"),
  "and drops the selection, so the next toggle is a plain Default call"
);
ok(
  r.shadowRoot.getElementById("p-label").textContent === "Default",
  "the priority picker reads Default afterwards"
);
ok(r.shadowRoot.getElementById("t").disabled === true, "and the duration picker is disabled again");
calls.length = 0;
const afterRel = { states: {}, callService: (d, s, data) => calls.push({ d, s, data }) };
window.__priorityInternals.wrapCallService(afterRel);
afterRel.callService("light", "turn_off", { entity_id: "light.living_room" });
ok(
  calls.length === 1 && calls[0].data.priority === undefined,
  "a toggle straight after Release all carries no priority"
);

const htmlBefore = r.shadowRoot.getElementById("slots").innerHTML;
r._paintSlots();
r._paintSlots();
r._paintSlots();
ok(
  r.shadowRoot.getElementById("slots").innerHTML === htmlBefore,
  "repeated ticks do NOT rebuild the slot list (buttons stay clickable)"
);
r._array = {
  effective_priority: 4,
  slots: { "4": tree.slots["4"], "8": tree.slots["8"] },
};
r._paintSlots();
ok(
  r.shadowRoot.getElementById("slots").innerHTML !== htmlBefore,
  "but a real change to the tree does rebuild it"
);

r = mkRow("light.living_room", { effective_priority: null, slots: {} });
r._paintSlots();
ok(
  r.shadowRoot.getElementById("slots").innerHTML.includes("No commands recorded"),
  "empty array says so rather than rendering nothing"
);

r = mkRow("light.living_room", {
  effective_priority: 3,
  slots: {
    "3": {
      domain: "light",
      service: "turn_on",
      data: { brightness_pct: 47 },
      expires_at: null,
    },
  },
});
r._paintSlots();
ok(
  r.shadowRoot.getElementById("slots").innerHTML.includes("ON 47%"),
  "shows the commanded value, not just on/off"
);
ok(
  !r.shadowRoot.getElementById("slots").innerHTML.includes("left"),
  "a slot with no lease shows no countdown"
);

// Adaptive Lighting and most integrations send raw brightness (0-255), not brightness_pct.
r = mkRow("light.living_room", {
  effective_priority: 4,
  slots: {
    "4": { domain: "light", service: "turn_on", data: { brightness: 200 }, expires_at: null },
  },
});
r._paintSlots();
ok(
  r.shadowRoot.getElementById("slots").innerHTML.includes("ON 78%"),
  "raw brightness is shown as a percentage"
);

console.log("\n-- command interception --");
const internals = window.__priorityInternals;
const SEL = internals.selections;
SEL.clear();

const mkHass = () => {
  const h = { states: hass.states, callService: (d, s, data, target) => { calls.push({ d, s, data, target }); } };
  internals.wrapCallService(h);
  return h;
};

calls.length = 0;
let h = mkHass();
h.callService("light", "turn_on", { entity_id: "light.living_room", brightness_pct: 47 });
ok(calls[0].data.priority === undefined, "nothing selected -> ordinary call passes through untouched");
ok(calls[0].data.brightness_pct === 47, "payload preserved");

const armed = mkRow("light.living_room");
armed._priority = 1;
armed._ttl = 1800;
armed._select(1, 1800);
ok(SEL.get("light.living_room").priority === 1, "picker arms the selection");

calls.length = 0;
h = mkHass();
h.callService("light", "turn_on", { entity_id: "light.living_room", brightness_pct: 47 });
ok(calls[0].data.priority === 1, "armed -> the stock brightness command carries the level");
ok(calls[0].data.priority_ttl === 1800, "armed -> and the lease");
ok(calls[0].data.brightness_pct === 47, "armed -> original payload still intact");

calls.length = 0;
h.callService("light", "turn_off", { entity_id: "light.living_room" });
ok(calls[0].data.priority === 1, "applies to any arbitrated service, not just turn_on");

calls.length = 0;
h.callService("light", "turn_on", { entity_id: "light.other" });
ok(calls[0].data.priority === undefined, "only the armed entity is affected");

calls.length = 0;
h.callService("homeassistant", "update_entity", { entity_id: "light.living_room" });
ok(
  calls[0].data.priority === undefined,
  "never injected into a service that would reject it"
);

calls.length = 0;
h.callService("light", "turn_on", {}, { entity_id: ["light.living_room"] });
ok(calls[0].data.priority === 1, "resolves entities from the target block too");

calls.length = 0;
h.callService("light", "turn_on", { entity_id: ["light.living_room", "light.other"] });
ok(
  calls[0].data.priority === undefined,
  "a call mixing armed and unarmed targets carries no level at all"
);

armed._select(8, 1800);
ok(!SEL.has("light.living_room"), "Default clears the selection");
calls.length = 0;
h.callService("light", "turn_on", { entity_id: "light.living_room" });
ok(calls[0].data.priority === undefined, "disarmed -> pass-through again");

armed._select(1, 0);
armed.disconnectedCallback();
ok(!SEL.has("light.living_room"), "disconnect clears the selection");

const h2 = mkHass();
internals.wrapCallService(h2);
internals.wrapCallService(h2);
calls.length = 0;
h2.callService("light", "turn_on", { entity_id: "light.living_room" });
ok(calls.length === 1, "wrapping is idempotent - one call in, one call out");

console.log("\n-- groups: a member's own toggle carries the group's level --");
SEL.clear();
const groupStates = {
  ...hass.states,
  "light.downstairs": { entity_id: "light.downstairs", state: "on",
    attributes: { entity_id: ["light.living_room", "light.kitchen_group"] } },
  "light.kitchen_group": { entity_id: "light.kitchen_group", state: "on",
    attributes: { entity_id: ["light.kitchen", "light.downstairs"] } },
};
const gCalls = [];
const gh = { states: groupStates, callService: (d, s, data) => gCalls.push({ d, s, data }) };
internals.wrapCallService(gh);

const grp = new Row();
grp._hass = gh;
grp.stateObj = { entity_id: "light.downstairs" };
grp._priority = 3;
grp._select(3, 0);
gh.callService("light", "toggle", { entity_id: "light.living_room" });
ok(gCalls[0].data.priority === 3, "a member toggled from the group dialog carries the level");
gh.callService("light", "turn_off", { entity_id: "light.kitchen" });
ok(gCalls[1].data.priority === 3, "so does a member of a nested group");
ok(SEL.size === 4, "a group that contains itself does not loop, got " + SEL.size);

const own = { priority: 1, ttl: 0 };
SEL.set("light.kitchen", own);
grp.disconnectedCallback();
ok(!SEL.has("light.downstairs") && !SEL.has("light.living_room"), "closing the dialog disarms the group and its members");
ok(SEL.get("light.kitchen") === own, "but leaves a member another row armed for itself");
SEL.clear();

const drill = new Row();
drill._hass = gh;
drill.stateObj = { entity_id: "light.downstairs" };
drill._priority = 2;
drill._select(2, 0);
drill.stateObj = { entity_id: "light.living_room" };
ok(drill._priority === 8 && SEL.size === 0, "a row moved to another entity starts back at Default");

const fresh = new Row();
fresh._hass = gh;
fresh.stateObj = { entity_id: "light.downstairs" };
ok(SEL.size === 0, "opening a group's dialog arms nothing");
SEL.clear();

const ownLevelChecks = async () => {
  console.log("\n-- a user whose own level is above Default --");
  const open = async (entityId, level) => {
    const row = new Row();
    row.hass = {
      ...hass,
      connection: {
        sendMessagePromise: async () => ({
          response: { arrays: {}, ...(level ? { default_priority: level } : {}) },
        }),
      },
    };
    row.stateObj = { entity_id: entityId };
    await row._fetch();
    return row;
  };
  const send = (entityId) => {
    calls.length = 0;
    mkHass().callService("light", "turn_on", { entity_id: entityId });
    return calls[0].data;
  };
  const choose = (row, priority, ttl = 0) => {
    row._priority = priority;
    row._ttl = ttl;
    row._select(priority, ttl);
    row._paintStatus();
  };
  const id = "light.living_room";
  const label = (row) => row.shadowRoot.getElementById("p-label").textContent;
  const hint = (row) => row.shadowRoot.getElementById("hint").textContent;
  SEL.clear();

  const own = await open(id, 3);
  ok(label(own) === "Manual", "the picker starts on the level their commands use");
  ok(hint(own).includes("at Manual"), "and the hint names it");
  ok(own.shadowRoot.getElementById("t").disabled === false, "with a lease on offer");
  ok(send(id).priority === undefined, "opening it arms nothing");

  choose(own, 8);
  ok(send(id).priority === 8, "choosing Default sends it");
  ok(hint(own).includes("at Default"), "and the hint says so");
  choose(own, 8, 1800);
  ok(send(id).priority_ttl === undefined, "without a lease the integration would reject");

  choose(own, 3);
  ok(send(id).priority === undefined, "going back to their own level sends nothing extra");
  choose(own, 3, 1800);
  ok(
    send(id).priority === 3 && send(id).priority_ttl === 1800,
    "a lease on their own level carries both"
  );

  own._release();
  ok(label(own) === "Manual" && !SEL.has(id), "Release all goes back to their own level, disarmed");

  const picked = await open(id, 3);
  choose(picked, 5);
  await picked._fetch();
  ok(picked._priority === 5 && SEL.get(id).priority === 5, "a refresh leaves a chosen level alone");
  picked.disconnectedCallback();

  const next = new Row();
  next.hass = hass;
  next.stateObj = { entity_id: "light.other" };
  ok(label(next) === "Manual", "the next dialog opens on it without waiting for the read");

  const older = await open(id);
  ok(label(older) === "Manual", "a response that omits the level changes nothing");

  const back = await open(id, 8);
  ok(label(back) === "Default" && hint(back).includes("Normal behaviour"), "and it follows the option back to Default");
  SEL.clear();
};

console.log("\n-- more-info injection --");
const inject = window.__priorityInternals.injectPriorityRow;
ok(typeof inject === "function", "injection helper exposed for testing");

// Unsupported internals: whatever shape the host takes, it must never throw or half-render.
const bad = [
  undefined,
  null,
  {},
  { shadowRoot: null },
  { shadowRoot: new El("s") },
  { shadowRoot: new El("s"), hass: null, stateObj: { entity_id: "light.a" } },
  { shadowRoot: new El("s"), hass, stateObj: null },
  { shadowRoot: new El("s"), hass, stateObj: {} },
  { shadowRoot: new El("s"), hass, entityId: "nope.missing" },
];
let injThrew = null;
for (const b of bad) {
  try {
    inject(b);
  } catch (e) {
    injThrew = injThrew || e.message;
  }
}
ok(!injThrew, "injection survives every malformed host: " + (injThrew || "none"));

const goodHost = { shadowRoot: new El("s"), hass, stateObj: hass.states["light.living_room"] };
goodHost.stateObj.entity_id = "light.living_room";
let appended = null;
goodHost.shadowRoot.appendChild = (c) => (appended = c);
goodHost.shadowRoot.querySelector = () => null;
inject(goodHost);
ok(appended && appended.tagName === "priority-row", "injects a row for an arbitrated entity");
ok(
  appended && appended.stateObj && appended.stateObj.entity_id === "light.living_room",
  "row wired to the entity"
);
ok(appended && appended.hass === hass, "row wired to hass");

const sensorHost = {
  shadowRoot: new El("s"),
  hass,
  stateObj: { entity_id: "sensor.temperature" },
};
let sensorAppended = false;
sensorHost.shadowRoot.appendChild = () => (sensorAppended = true);
sensorHost.shadowRoot.querySelector = () => null;
inject(sensorHost);
ok(!sensorAppended, "no row on a sensor");

let originalRan = false;
let patchedHost = null;
class FakeMoreInfo {
  updated() {
    originalRan = true;
  }
}
const defined = {};
global.customElements.whenDefined = (t) => Promise.resolve(defined[t]);
global.customElements.get = (t) => defined[t];
defined["ha-more-info-info"] = FakeMoreInfo;
defined["more-info-content"] = FakeMoreInfo;
window.__priorityInternals.patchMoreInfo();
setTimeout(() => {
  const inst = new FakeMoreInfo();
  inst.shadowRoot = new El("s");
  inst.shadowRoot.querySelector = () => null;
  inst.shadowRoot.appendChild = (c) => (patchedHost = c);
  inst.hass = hass;
  inst.stateObj = { entity_id: "switch.pump" };
  inst.updated({});
  ok(originalRan, "patched updated() still calls the original");
  ok(
    patchedHost && patchedHost.tagName === "priority-row",
    "patched updated() injects the row"
  );
  ok(FakeMoreInfo.__priorityPatched === true, "patch is marked, so it cannot double-apply");

  console.log("\n-- hand-rolled pickers --");

  const pk = mkRow("switch.pump");
  ok(
    !pk.shadowRoot.innerHTML.includes("<select") &&
      !pk.shadowRoot.innerHTML.includes("<ha-select"),
    "no native select and no ha-select anywhere in the row"
  );
  ok(
    pk.shadowRoot.getElementById("p-label").textContent === "Default",
    "closed picker shows the level name, not its number"
  );

  const pBtn = pk.shadowRoot.getElementById("p");
  const pMenu = pk.shadowRoot.getElementById("p-menu");
  ok(pMenu.hidden === true, "menu starts closed");

  const opts = pMenu.querySelectorAll("[data-v]");
  ok(opts.length === 8, `every level is an option, got ${opts.length}`);

  const slotsBefore = pk.shadowRoot.getElementById("slots").innerHTML;
  pBtn.onclick();
  ok(pMenu.hidden === false, "tapping the button opens the menu");

  pk._array = { effective_priority: 3, slots: { "3": { service: "turn_on", data: {} } } };
  pk._paintSlots();
  ok(
    pk.shadowRoot.getElementById("slots").innerHTML === slotsBefore,
    "an open menu really does freeze the repaint, not just set a flag"
  );

  SEL.clear();
  opts.find((o) => o.getAttribute("data-v") === "1").onclick();
  ok(pk._priority === 1, "choosing an option commits the level");
  ok(
    SEL.get("switch.pump") && SEL.get("switch.pump").priority === 1,
    "and arms the selection the interceptor reads"
  );
  ok(pMenu.hidden === true, "choosing closes the menu");
  ok(
    pk.shadowRoot.getElementById("slots").innerHTML.includes("Manual"),
    "and closing repaints whatever the freeze skipped"
  );
  ok(
    pk.shadowRoot.getElementById("p-label").textContent === "Manual Emergency",
    "the closed picker shows what was chosen"
  );

  pBtn.onclick();
  ok(pMenu.hidden === false, "reopens");
  pBtn.onclick();
  ok(pMenu.hidden === true, "tapping the button again closes it");

  pBtn.onclick();
  pk.shadowRoot.getElementById("t").onclick();
  ok(
    pMenu.hidden === true &&
      pk.shadowRoot.getElementById("t-menu").hidden === false,
    "opening one picker closes the other"
  );

  pk._closeMenus();
  ok(
    pk.shadowRoot.getElementById("t-menu").hidden === true,
    "_closeMenus puts every open list away"
  );

  const lease = mkRow("switch.pump");
  ok(
    lease.shadowRoot.getElementById("t").disabled === true,
    "lease picker disabled at Default"
  );
  lease.shadowRoot
    .getElementById("p-menu")
    .querySelectorAll("[data-v]")
    .find((o) => o.getAttribute("data-v") === "3")
    .onclick();
  ok(
    lease.shadowRoot.getElementById("t").disabled === false,
    "and enabled once a real level is chosen"
  );

  console.log("\n-- level names come from the backend --");
  const renamedSensor = {
    state: "0",
    attributes: {
      overrides: {},
      priority_levels: { ...LEVEL_NAMES, 2: "Burst <pipe>", 8: "Normal" },
    },
  };
  const renamed = { states: { "sensor.active_overrides": renamedSensor }, callService: () => {} };
  const rn = mkRow("switch.pump");
  rn.hass = renamed;
  const rnHtml = rn.shadowRoot.innerHTML;
  ok(rnHtml.includes("Burst &lt;pipe&gt;"), "a rename relabels the row, escaped");
  ok(!rnHtml.includes("Burst <pipe>"), "a user's name is never markup");
  ok(
    rn.shadowRoot.getElementById("p-label").textContent === "Normal",
    "a renamed Default is still what the row starts on"
  );
  ok(rn._priority === 8, "and the level underneath it is still 8");

  const rc = new registry["priority-control-card"]();
  rc.setConfig({ entities: ["switch.pump"], default_priority: 8 });
  rc.hass = renamed;
  ok(rc._controls.innerHTML.includes("2 - Burst &lt;pipe&gt;"), "control card picks up the rename");
  ok(rc._note.textContent.startsWith("Normal:"), "and names Default by its new name");

  const oc2 = new registry["priority-overrides-card"]();
  oc2.setConfig({});
  oc2.hass = renamed;
  ok(oc2._body.innerHTML.includes("running at Normal"), "overrides card names Default by its new name");
  if (oc2._timer) window.clearInterval(oc2._timer);

  // The merge toggle: offered where a service can merge, armed with the level, off at Default.
  const base = hass.states["sensor.active_overrides"];
  const mergeSensor = (on) => ({
    ...base,
    attributes: {
      ...base.attributes,
      merge_down: on,
      merge_services: { light: ["turn_on"], fan: ["turn_on"] },
    },
  });
  const mh = {
    states: { ...hass.states, "sensor.active_overrides": mergeSensor(false) },
    callService: (d, s, data) => calls.push({ d, s, data }),
  };
  SEL.clear();
  const mr = mkRow("light.living_room");
  mr.hass = mh;
  const mbtn = mr.shadowRoot.getElementById("m");
  ok(mbtn && mbtn.hidden === false, "merge toggle shows for a light");
  ok(mbtn.disabled === true, "and is disabled until a level is picked");
  mr._priority = 3;
  mr._select(3, 0);
  mr._paintStatus();
  ok(mbtn.disabled === false, "picking a level enables it");
  calls.length = 0;
  mh.callService("light", "turn_on", { entity_id: "light.living_room" });
  ok(calls[0].data.priority === 3 && calls[0].data.priority_merge === false, "an armed row sends the option's value");
  mbtn.onclick();
  calls.length = 0;
  mh.callService("light", "turn_on", { entity_id: "light.living_room" });
  ok(calls[0].data.priority_merge === true, "tapping the toggle flips priority_merge");
  ok(
    mr.shadowRoot.getElementById("hint").textContent.includes("filling unset settings"),
    "and the hint says so"
  );

  const fresh = mkRow("light.living_room");
  fresh.hass = { ...mh, states: { ...mh.states, "sensor.active_overrides": mergeSensor(true) } };
  fresh._priority = 3;
  fresh._select(3, 0);
  ok(SEL.get("light.living_room").merge === true, "an untouched toggle follows the option");
  fresh._disarm();
  mr._disarm();

  const sr = mkRow("switch.pump");
  sr.hass = mh;
  ok(sr.shadowRoot.getElementById("m").hidden === true, "no toggle where nothing can merge");
  sr._priority = 3;
  sr._select(3, 0);
  calls.length = 0;
  mh.callService("switch", "turn_on", { entity_id: "switch.pump" });
  ok(
    calls[0].data.priority === 3 && calls[0].data.priority_merge === undefined,
    "and no priority_merge is sent for it"
  );
  sr._disarm();

  const mc = new registry["priority-control-card"]();
  mc.setConfig({ entities: ["light.living_room"], default_priority: 3 });
  mc.hass = mh;
  ok(mc._controls.innerHTML.includes("data-merge"), "control card offers the toggle for a light");
  calls.length = 0;
  mc._command("light.living_room", "on");
  ok(calls[0].data.priority_merge === false, "control card sends the option's value");
  mc._controls.querySelector("[data-merge]").onclick();
  calls.length = 0;
  mc._command("light.living_room", "on");
  ok(calls[0].data.priority_merge === true, "and the toggled value once tapped");
  const sc = new registry["priority-control-card"]();
  sc.setConfig({ entities: ["switch.pump"], default_priority: 3 });
  sc.hass = mh;
  ok(!sc._controls.innerHTML.includes("data-merge"), "no toggle on a card with nothing that merges");

  // HA 2026.10 replaces window.customElements with a scoped-registry polyfill after we load.
  const swapped = {};
  global.window.customElements = {
    define: (n, c) => {
      swapped[n] = c;
    },
    get: (n) => swapped[n],
  };
  setTimeout(() => {
    ok(
      ["priority-overrides-card", "priority-control-card", "priority-row", "priority-feature"].every(
        (tag) => swapped[tag] === registry[tag]
      ),
      "every element is registered again with a registry swapped in later"
    );
    ownLevelChecks()
      .catch((err) => ok(false, "own-level checks threw: " + err.stack))
      .then(() => {
        console.log(fails ? `\n${fails} FAILURES` : "\nall card checks passed");
        process.exit(fails ? 1 : 0);
      });
  }, 150);
}, 10);
