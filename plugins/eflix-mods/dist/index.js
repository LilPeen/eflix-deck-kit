// E-Flix Mods: hand-written Decky frontend (no build step). Uses the loader's globals (SP_REACT, DFL).
const manifest = {"name":"E-Flix Mods"};
const conn = window.__DECKY_SECRET_INTERNALS_DO_NOT_USE_OR_YOU_WILL_BE_FIRED_deckyLoaderAPIInit;
let api;
try { api = conn.connect(2, manifest.name); } catch { api = conn.connect(1, manifest.name); }
const call = api.call;
const h = window.SP_REACT.createElement;
const { useState, useEffect } = window.SP_REACT;

function Icon() {
  return h("svg", { viewBox: "0 0 24 24", width: "1em", height: "1em", fill: "currentColor" },
    h("path", { d: "M7 6h3v2H8v8h2v2H7a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1zm10 0a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1h-3v-2h2V8h-2V6h3zM11 11h2v2h-2z" }));
}

function Content() {
  const [st, setSt] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = async () => { try { setSt(await call("status")); } catch (e) { setSt({ error: String(e), games: [] }); } };
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, []);
  if (!st) return h(DFL.PanelSection, null, h(DFL.PanelSectionRow, null, h("div", null, "Loading...")));
  if (st.missing) return h(DFL.PanelSection, null, h(DFL.PanelSectionRow, null, h("div", null, "The E-Flix Switch mods aren't installed on this Deck.")));
  const flip = async (g, m, on) => {
    setBusy(true);
    await call("set_mod", g.tid, m.name, on);
    setBusy(false);
    await load();
  };
  const sections = [];
  sections.push(h(DFL.PanelSection, { key: "about" },
    h(DFL.PanelSectionRow, null, h("div", { style: { fontSize: "12px", lineHeight: "16px", opacity: 0.85 } },
      st.eden_open
        ? h("b", null, "Close the Switch game first, then you can change its mods.")
        : "Mods change how a Switch game looks or runs. Turn one on, then start the game. If a game acts strange, turn its mods back off."))));
  for (const g of (st.games || [])) {
    sections.push(h(DFL.PanelSection, { key: g.tid, title: g.game },
      g.mods.map(m => h(DFL.PanelSectionRow, { key: m.name },
        h(DFL.ToggleField, { label: m.name.replace(/\s*\(v[\d.]+\)/, ""), description: m.desc, checked: m.on,
          disabled: busy || st.eden_open, onChange: on => flip(g, m, on) })))));
  }
  if (!(st.games || []).length) sections.push(h(DFL.PanelSection, { key: "none" }, h(DFL.PanelSectionRow, null, h("div", null, "No Switch mods found."))));
  return h("div", null, sections);
}

var index = DFL.definePlugin(() => ({
  name: "E-Flix Mods",
  title: h("div", { className: DFL.staticClasses.Title }, "E-Flix Mods"),
  content: h(Content, null),
  icon: h(Icon, null),
}));

export { index as default };
