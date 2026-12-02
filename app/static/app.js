"use strict";

/* ---------- Konstanten (Spiegel von app/settings.py + layouts.py) ---------- */
const BLEED = 3, PAGE = 300, SPREAD_W = 606, SPREAD_H = 306;
const OV_MARGIN = 25, OV_GAP = 10, OV_FRAME = 3;
const COVER_BLEED = 10, COVER_OVERHANG = 3;
const ZOOM_MIN = 0.2, ZOOM_MAX = 4;
const LAYOUT_LABELS = {
  pages: "Einzelseiten gestalten",
  full: "Foto auf Doppelseite",
  bg2: "Hintergrundfoto + 2 Fotos",
  bg4: "Hintergrundfoto + 4 Fotos",
};
const PAGE_LAYOUT_LABELS = { empty: "Leer / nur Text", one: "1 Foto", two: "2 Fotos", four: "4 Fotos" };

/* ---------- State ---------- */
const state = {
  project: null,
  images: [],
  spreadIdx: 0,
  mode: "book",           // "book" | "cover"
  selected: null,         // {type:"slot", key} | {type:"text", idx}
  scale: 1,
  saveTimer: null,
};
const imgMeta = {};       // name -> {w, h}

const $ = (sel) => document.querySelector(sel);

/* ---------- Hilfen ---------- */
function px(mm) { return mm * state.scale; }

function currentSpread() {
  if (!state.project) return null;
  return state.project.spreads[state.spreadIdx];
}

function clampZoom(z) { return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, z)); }

function insetRect(rect, m) {
  if (!m || m <= 0) return rect;
  return [rect[0] + m, rect[1] + m, rect[2] - 2 * m, rect[3] - 2 * m];
}

function pageRects(layout, margin) {
  if (layout === "one") return [insetRect([0, 0, 300, 300], margin)];
  if (layout === "two") return [
    insetRect([0, 0, 150, 300], margin), insetRect([150, 0, 150, 300], margin)];
  if (layout === "four") return [
    insetRect([0, 0, 150, 150], margin), insetRect([150, 0, 150, 150], margin),
    insetRect([0, 150, 150, 150], margin), insetRect([150, 150, 150, 150], margin)];
  return [];
}

function pageOffset(side) {
  return side === "left" ? BLEED : BLEED + PAGE;
}

function spreadSlotDefs(spread) {
  const L = spread.layout;
  const margin = +spread.margin_mm || 0;
  if (L === "full") {
    return [{ key: "bg", kind: "photo", page: "spread", rect: insetRect([0, 0, SPREAD_W, SPREAD_H], margin) }];
  }
  if (L === "bg2" || L === "bg4") {
    const defs = [{ key: "bg", kind: "photo", page: "spread", rect: insetRect([0, 0, SPREAD_W, SPREAD_H], margin) }];
    const x0 = BLEED + OV_MARGIN + margin, x1 = BLEED + 2 * PAGE - OV_MARGIN - margin;
    const y0 = BLEED + OV_MARGIN + margin, y1 = SPREAD_H - BLEED - OV_MARGIN - margin;
    let rects;
    if (L === "bg2") {
      const w = (x1 - x0 - OV_GAP) / 2;
      rects = [[x0, y0, w, y1 - y0], [x0 + w + OV_GAP, y0, w, y1 - y0]];
    } else {
      const w = (x1 - x0 - OV_GAP) / 2, h = (y1 - y0 - OV_GAP) / 2;
      rects = [
        [x0, y0, w, h], [x0 + w + OV_GAP, y0, w, h],
        [x0, y0 + h + OV_GAP, w, h], [x0 + w + OV_GAP, y0 + h + OV_GAP, w, h],
      ];
    }
    rects.forEach((r, i) => defs.push({ key: `ov${i}`, kind: "overlay", page: "spread", rect: r }));
    return defs;
  }
  const defs = [];
  for (const side of ["left", "right"]) {
    const pl = spread.page_layouts[side];
    pageRects(pl, margin).forEach((r, i) =>
      defs.push({ key: `${side}${i}`, kind: "photo", page: side, rect: [r[0] + pageOffset(side), r[1], r[2], r[3]] }));
  }
  return defs;
}

function totalPageCount() {
  if (!state.project) return 0;
  let n = 0;
  for (const s of state.project.spreads) n += (s.kind === "single_right" ? 1 : 2);
  return n + 1;
}

function scheduleSave() {
  $("#save-state").textContent = "Speichern…";
  clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(saveNow, 700);
}

async function saveNow() {
  const res = await fetch("/api/project", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project: state.project }),
  });
  $("#save-state").textContent = res.ok ? "Gespeichert" : "Fehler beim Speichern";
}

/* ---------- Bild-Metadaten ---------- */
function ensureMeta(name, cb) {
  if (imgMeta[name]) { cb(imgMeta[name]); return; }
  const im = new Image();
  im.onload = () => { imgMeta[name] = { w: im.naturalWidth, h: im.naturalHeight }; cb(imgMeta[name]); };
  im.src = `/api/image?name=${encodeURIComponent(name)}`;
}

function applySlotBackground(el, name, crop, wmm, hmm, bgColor) {
  ensureMeta(name, (m) => {
    const wp = px(wmm), hp = px(hmm);
    const cover = Math.max(wp / m.w, hp / m.h);
    const zoom = clampZoom(crop.zoom ?? 1);
    const sw = m.w * cover * zoom, sh = m.h * cover * zoom;
    const fx = crop.fx ?? 0.5, fy = crop.fy ?? 0.5;
    el.style.backgroundColor = bgColor || "#fff";
    el.style.backgroundImage = `url(/api/image?name=${encodeURIComponent(name)})`;
    el.style.backgroundRepeat = "no-repeat";
    el.style.backgroundSize = `${sw}px ${sh}px`;
    el.style.backgroundPosition = `${fx * (wp - sw)}px ${fy * (hp - sh)}px`;
  });
}

/* ---------- Rendern: Buch ---------- */
function render() {
  renderPool();
  if (!state.project) {
    $("#stage").classList.add("hidden");
    $("#welcome").classList.remove("hidden");
    $("#spread-toolbar").classList.add("hidden");
    $("#toolbar-bottom").classList.add("hidden");
    $("#inspector").classList.add("hidden");
    return;
  }
  $("#welcome").classList.add("hidden");
  $("#stage").classList.remove("hidden");
  $("#toolbar-bottom").classList.remove("hidden");
  $("#inspector").classList.remove("hidden");
  if (state.mode === "cover") renderCover();
  else renderSpread();
  renderInspector();
}

function renderPool() {
  const grid = $("#pool-grid");
  grid.innerHTML = "";
  for (const name of state.images) {
    const d = document.createElement("div");
    d.className = "pool-item";
    d.style.backgroundImage = `url(/api/thumb?name=${encodeURIComponent(name)})`;
    d.title = name;
    d.draggable = true;
    d.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", name);
      e.dataTransfer.effectAllowed = "copy";
    });
    grid.appendChild(d);
  }
}

function renderSpread() {
  const spread = currentSpread();
  const stage = $("#stage");
  const wrap = $("#stage-wrap");
  stage.innerHTML = "";
  state.scale = Math.max(0.3, Math.min((wrap.clientWidth - 60) / SPREAD_W, (wrap.clientHeight - 60) / SPREAD_H));
  stage.style.width = px(SPREAD_W) + "px";
  stage.style.height = px(SPREAD_H) + "px";

  $("#spread-toolbar").classList.remove("hidden");
  $("#spread-pos").textContent =
    (spread.kind === "single_right" ? "Startseite (rechts)" : "Doppelseite") +
    `  ${state.spreadIdx + 1}/${state.project.spreads.length}`;
  $("#page-count").textContent = `Umschlag + ${totalPageCount() - 1} Seiten`;
  $("#in-margin").value = +spread.margin_mm || 0;
  $("#in-bgcolor").value = spread.bg_color || "#ffffff";

  const selLayout = $("#sel-layout");
  selLayout.innerHTML = Object.entries(LAYOUT_LABELS).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
  selLayout.value = spread.layout;
  const pls = $("#page-layout-selects");
  pls.classList.toggle("hidden", spread.layout !== "pages");
  if (spread.layout === "pages") {
    for (const [id, side] of [["#sel-left", "left"], ["#sel-right", "right"]]) {
      const el = $(id);
      el.innerHTML = Object.entries(PAGE_LAYOUT_LABELS).map(([k, v]) => `<option value="${k}">${v}</option>`).join("");
      el.value = spread.page_layouts[side];
    }
  }

  const first = state.spreadIdx === 0;
  const bgColor = spread.bg_color || "#ffffff";
  stage.appendChild(div("bleed-bg", px(0), px(0), px(BLEED + PAGE), px(SPREAD_H)));
  if (!first) stage.appendChild(div("bleed-bg", px(BLEED + PAGE), px(0), px(BLEED + PAGE), px(SPREAD_H)));
  const leftPage = div("page-bg", px(BLEED), px(BLEED), px(PAGE), px(PAGE));
  leftPage.style.background = first ? "#fff" : bgColor;
  stage.appendChild(leftPage);
  if (!first) {
    const rightPage = div("page-bg", px(BLEED + PAGE), px(BLEED), px(PAGE), px(PAGE));
    rightPage.style.background = bgColor;
    stage.appendChild(rightPage);
    stage.appendChild(div("spine-line", px(BLEED + PAGE), 0, 1, px(SPREAD_H)));
  }

  const defs = spreadSlotDefs(spread);
  for (const def of defs) {
    const slot = spread.slots.find((s) => s.key === def.key);
    if (!slot) continue;
    const rect = slot.rect || def.rect;
    if (def.kind === "overlay") {
      stage.appendChild(div("slot-frame",
        px(rect[0] - OV_FRAME), px(rect[1] - OV_FRAME),
        px(rect[2] + 2 * OV_FRAME), px(rect[3] + 2 * OV_FRAME)));
    }
    const el = div("slot", px(rect[0]), px(rect[1]), px(rect[2]), px(rect[3]));
    el.dataset.key = def.key;
    if (slot.image) applySlotBackground(el, slot.image, slot.crop, rect[2], rect[3], bgColor);
    else el.classList.add("empty");
    if (state.selected?.type === "slot" && state.selected.key === def.key) el.classList.add("selected");
    wireSlot(el, slot, def, rect);
    stage.appendChild(el);
  }

  for (const [i, t] of (spread.texts || []).entries()) {
    stage.appendChild(makeTextEl(t, i, (el) => renderTextContent(el, t)));
  }
}

function div(cls, x, y, w, h) {
  const d = document.createElement("div");
  d.className = cls;
  d.style.left = x + "px"; d.style.top = y + "px";
  d.style.width = w + "px"; d.style.height = h + "px";
  return d;
}

function slotRectInBounds(rect) {
  const x = Math.min(SPREAD_W - 10, Math.max(0, rect[0]));
  const y = Math.min(SPREAD_H - 10, Math.max(0, rect[1]));
  const w = Math.min(SPREAD_W - x, Math.max(10, rect[2]));
  const h = Math.min(SPREAD_H - y, Math.max(10, rect[3]));
  return [x, y, w, h];
}

function wireSlot(el, slot, def, rect) {
  el.addEventListener("click", (e) => {
    e.stopPropagation();
    select({ type: "slot", key: def.key });
  });
  el.addEventListener("dragover", (e) => { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; });
  el.addEventListener("drop", (e) => {
    e.preventDefault();
    const name = e.dataTransfer.getData("text/plain");
    if (!name) return;
    slot.image = name;
    slot.crop = { fx: 0.5, fy: 0.5, zoom: 1 };
    select({ type: "slot", key: def.key });
    scheduleSave();
    render();
  });
  el.addEventListener("wheel", (e) => {
    if (state.selected?.type !== "slot" || state.selected.key !== def.key || !slot.image) return;
    e.preventDefault();
    slot.crop.zoom = clampZoom((slot.crop.zoom || 1) * (e.deltaY < 0 ? 1.08 : 1 / 1.08));
    scheduleSave();
    render();
  }, { passive: false });
  el.addEventListener("mousedown", (e) => {
    if (state.selected?.type !== "slot" || state.selected.key !== def.key) return;
    if (!slot.image || e.target.classList.contains("slot-handle")) return;
    e.preventDefault();
    const startX = e.clientX, startY = e.clientY;
    const fx0 = slot.crop.fx ?? 0.5, fy0 = slot.crop.fy ?? 0.5;
    const move = (ev) => {
      ensureMeta(slot.image, (m) => {
        const wp = px(rect[2]), hp = px(rect[3]);
        const cover = Math.max(wp / m.w, hp / m.h);
        const zoom = clampZoom(slot.crop.zoom || 1);
        const sw = m.w * cover * zoom, sh = m.h * cover * zoom;
        if (Math.abs(wp - sw) < 0.5 && Math.abs(hp - sh) < 0.5) return;
        slot.crop.fx = Math.min(1, Math.max(0, fx0 + (ev.clientX - startX) / Math.max(0.5, wp - sw)));
        slot.crop.fy = Math.min(1, Math.max(0, fy0 + (ev.clientY - startY) / Math.max(0.5, hp - sh)));
        applySlotBackground(el, slot.image, slot.crop, rect[2], rect[3], currentSpread().bg_color);
        scheduleSave();
      });
    };
    const up = () => { document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up); };
    document.addEventListener("mousemove", move);
    document.addEventListener("mouseup", up);
  });

  if (state.selected?.type === "slot" && state.selected.key === def.key) {
    for (const corner of ["nw", "ne", "sw", "se"]) {
      const h = document.createElement("div");
      h.className = `slot-handle handle-${corner}`;
      h.addEventListener("mousedown", (e) => {
        e.stopPropagation(); e.preventDefault();
        select({ type: "slot", key: def.key });
        const startX = e.clientX, startY = e.clientY;
        const r0 = [...rect];
        const move = (ev) => {
          const dx = (ev.clientX - startX) / state.scale;
          const dy = (ev.clientY - startY) / state.scale;
          let [x, y, w, hh] = r0;
          if (corner.includes("w")) { x = r0[0] + dx; w = r0[2] - dx; }
          if (corner.includes("e")) { w = r0[2] + dx; }
          if (corner.includes("n")) { y = r0[1] + dy; hh = r0[3] - dy; }
          if (corner.includes("s")) { hh = r0[3] + dy; }
          slot.rect = slotRectInBounds([x, y, w, hh]);
          slot.custom_rect = true;
          scheduleSave();
          render();
        };
        const up = () => { document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up); };
        document.addEventListener("mousemove", move);
        document.addEventListener("mouseup", up);
      });
      el.appendChild(h);
    }
  }
}

function renderTextContent(el, t) {
  el.textContent = t.text;
  el.style.fontSize = (t.size * state.scale) + "px";
  el.style.color = t.color;
  el.style.fontWeight = t.bold ? "700" : "400";
  el.style.textAlign = t.align || "left";
  el.style.transform = t.rotation ? `rotate(${t.rotation}deg)` : "";
}

function makeTextEl(t, i, refit) {
  const el = document.createElement("div");
  el.className = "text-el";
  positionTextEl(el, t);
  refit(el);
  if (state.selected?.type === "text" && state.selected.idx === i) el.classList.add("selected");
  el.addEventListener("mousedown", (e) => {
    if (el.isContentEditable) return;
    e.stopPropagation(); e.preventDefault();
    select({ type: "text", idx: i });
    const startX = e.clientX, startY = e.clientY;
    const x0 = t.x, y0 = t.y;
    const move = (ev) => {
      t.x = x0 + (ev.clientX - startX) / state.scale;
      t.y = y0 + (ev.clientY - startY) / state.scale;
      positionTextEl(el, t);
      scheduleSave();
    };
    const up = () => { document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up); };
    document.addEventListener("mousemove", move);
    document.addEventListener("mouseup", up);
  });
  el.addEventListener("dblclick", (e) => {
    e.stopPropagation();
    el.contentEditable = "true";
    el.classList.add("editing");
    el.focus();
  });
  el.addEventListener("blur", () => {
    el.contentEditable = "false";
    el.classList.remove("editing");
    if (el.textContent !== t.text) { t.text = el.textContent; scheduleSave(); }
  });
  el.addEventListener("keydown", (e) => {
    if (e.key === "Escape") el.blur();
  });
  const handle = document.createElement("div");
  handle.className = "resize-handle";
  el.appendChild(handle);
  handle.addEventListener("mousedown", (e) => {
    e.stopPropagation(); e.preventDefault();
    const startX = e.clientX, startY = e.clientY;
    const w0 = t.w, h0 = t.h;
    const move = (ev) => {
      t.w = Math.max(20, w0 + (ev.clientX - startX) / state.scale);
      t.h = Math.max(10, h0 + (ev.clientY - startY) / state.scale);
      positionTextEl(el, t);
      scheduleSave();
    };
    const up = () => { document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up); };
    document.addEventListener("mousemove", move);
    document.addEventListener("mouseup", up);
  });
  return el;
}

function positionTextEl(el, t) {
  el.style.left = px(t.x) + "px";
  el.style.top = px(t.y) + "px";
  el.style.width = px(t.w) + "px";
  el.style.height = px(t.h) + "px";
}

function select(sel) {
  state.selected = sel;
  render();
}

/* ---------- Rendern: Umschlag ---------- */
function coverDims() {
  const spine = state.project.spine_width_mm;
  return { w: 2 * PAGE + spine + 2 * COVER_BLEED, h: PAGE + 2 * COVER_OVERHANG + 2 * COVER_BLEED, spine };
}

function renderCover() {
  const cover = state.project.cover;
  const stage = $("#stage");
  const wrap = $("#stage-wrap");
  stage.innerHTML = "";
  const { w, h, spine } = coverDims();
  state.scale = Math.max(0.3, Math.min((wrap.clientWidth - 60) / w, (wrap.clientHeight - 60) / h));
  stage.style.width = px(w) + "px";
  stage.style.height = px(h) + "px";
  $("#spread-toolbar").classList.add("hidden");
  $("#page-count").textContent = "";

  stage.style.background = cover.bg_color || "#ffffff";

  const regions = {
    back: [COVER_BLEED, COVER_BLEED + COVER_OVERHANG, PAGE, PAGE],
    spine: [COVER_BLEED + PAGE, COVER_BLEED + COVER_OVERHANG, spine, PAGE],
    front: [COVER_BLEED + PAGE + spine, COVER_BLEED + COVER_OVERHANG, PAGE, PAGE],
  };
  for (const key of ["back", "front"]) {
    const el = div("slot cover-slot", px(regions[key][0]), px(regions[key][1]), px(regions[key][2]), px(regions[key][3]));
    el.dataset.cover = key;
    const img = cover[key + "_image"];
    if (img) applySlotBackground(el, img, cover[key + "_crop"], regions[key][2], regions[key][3], cover.bg_color);
    else el.classList.add("empty");
    el.addEventListener("dragover", (e) => e.preventDefault());
    el.addEventListener("drop", (e) => {
      e.preventDefault();
      const name = e.dataTransfer.getData("text/plain");
      if (!name) return;
      cover[key + "_image"] = name;
      cover[key + "_crop"] = { fx: 0.5, fy: 0.5, zoom: 1 };
      scheduleSave(); render();
    });
    el.addEventListener("wheel", (e) => {
      const img = cover[key + "_image"];
      if (!img) return;
      e.preventDefault();
      const crop = cover[key + "_crop"];
      crop.zoom = clampZoom((crop.zoom || 1) * (e.deltaY < 0 ? 1.08 : 1 / 1.08));
      scheduleSave(); render();
    }, { passive: false });
    stage.appendChild(el);
  }
  stage.appendChild(div("spine-line", px(regions.spine[0]), 0, 1, px(h)));
  stage.appendChild(div("spine-line", px(regions.spine[0] + spine), 0, 1, px(h)));

  if (cover.spine_text) {
    const st = div("text-el", px(regions.spine[0]), px(regions.spine[1] + PAGE / 2 - 12), px(PAGE / 2), px(24));
    st.textContent = cover.spine_text;
    st.style.transform = "rotate(-90deg)";
    st.style.transformOrigin = "center";
    st.style.fontSize = px(cover.spine_text_size || 20) + "px";
    st.style.color = cover.spine_text_color || "#111";
    st.style.textAlign = "center";
    st.style.width = px(PAGE * 0.7) + "px";
    st.style.left = px(regions.spine[0] + spine / 2 - PAGE * 0.35) + "px";
    stage.appendChild(st);
  }
  for (const [i, t] of (cover.texts || []).entries()) {
    stage.appendChild(makeTextEl(t, i, (el) => renderTextContent(el, t)));
  }
}

/* ---------- Inspektor ---------- */
function renderInspector() {
  const body = $("#inspector-body");
  body.innerHTML = "";
  if (!state.project) return;
  if (state.mode === "cover") return renderCoverInspector(body);
  const spread = currentSpread();
  const slot = state.selected?.type === "slot"
    ? spread.slots.find((s) => s.key === state.selected.key) : null;
  const text = state.selected?.type === "text" ? (spread.texts || [])[state.selected.idx] : null;

  if (slot) {
    $("#inspector-title").textContent = "Bildfeld";
    const info = document.createElement("p");
    info.textContent = slot.image ? slot.image : "Kein Bild zugewiesen";
    body.appendChild(info);
    if (slot.image) {
      const hint = document.createElement("p");
      hint.className = "muted";
      hint.innerHTML =
        "Bild ziehen = Ausschnitt verschieben<br>" +
        "Mausrad = Bild größer/kleiner<br>" +
        "Eckpunkte = Rahmengröße ändern<br>" +
        "Zurücksetzen stellt Zoom, Position und Rahmen zurück";
      body.appendChild(hint);
      const reset = document.createElement("button");
      reset.textContent = "Bild zurücksetzen";
      reset.addEventListener("click", () => {
        slot.crop = { fx: 0.5, fy: 0.5, zoom: 1 };
        slot.rect = null;
        slot.custom_rect = false;
        scheduleSave(); render();
      });
      body.appendChild(reset);
      const clear = document.createElement("button");
      clear.textContent = "Bild entfernen";
      clear.className = "danger";
      clear.style.marginLeft = "8px";
      clear.addEventListener("click", () => { slot.image = null; scheduleSave(); render(); });
      body.appendChild(clear);
    }
  } else if (text) {
    $("#inspector-title").textContent = "Text";
    const mk = (label, el) => { const l = document.createElement("label"); l.textContent = label; body.appendChild(l); body.appendChild(el); };
    const size = document.createElement("input");
    size.type = "number"; size.min = 6; size.max = 200; size.value = text.size;
    size.addEventListener("change", () => { text.size = +size.value; scheduleSave(); render(); });
    mk("Schriftgröße (pt)", size);
    const color = document.createElement("input");
    color.type = "color"; color.value = text.color || "#111111";
    color.addEventListener("input", () => { text.color = color.value; scheduleSave(); render(); });
    mk("Farbe", color);
    const align = document.createElement("select");
    for (const [v, l] of [["left", "Linksbündig"], ["center", "Zentriert"], ["right", "Rechtsbündig"]]) {
      const o = document.createElement("option"); o.value = v; o.textContent = l; align.appendChild(o);
    }
    align.value = text.align || "left";
    align.addEventListener("change", () => { text.align = align.value; scheduleSave(); render(); });
    mk("Ausrichtung", align);
    const rot = document.createElement("select");
    for (const v of [0, 90, 180, 270]) {
      const o = document.createElement("option"); o.value = v; o.textContent = `${v}°`; rot.appendChild(o);
    }
    rot.value = text.rotation || 0;
    rot.addEventListener("change", () => { text.rotation = +rot.value; scheduleSave(); render(); });
    mk("Drehung", rot);
    const bold = document.createElement("button");
    bold.textContent = text.bold ? "Fett: an" : "Fett: aus";
    bold.addEventListener("click", () => { text.bold = !text.bold; scheduleSave(); render(); });
    body.appendChild(bold);
    const del = document.createElement("button");
    del.textContent = "Text löschen";
    del.className = "danger";
    del.style.marginLeft = "8px";
    del.addEventListener("click", () => {
      spread.texts.splice(state.selected.idx, 1);
      state.selected = null; scheduleSave(); render();
    });
    body.appendChild(del);
  } else {
    $("#inspector-title").textContent = "Optionen";
    const p = document.createElement("p");
    p.className = "muted";
    p.textContent = "Wähle ein Bildfeld oder Textfeld aus, um es anzupassen.";
    body.appendChild(p);
  }
}

function renderCoverInspector(body) {
  $("#inspector-title").textContent = "Umschlag";
  const cover = state.project.cover;
  const mk = (label, el) => { const l = document.createElement("label"); l.textContent = label; body.appendChild(l); body.appendChild(el); };
  const spine = document.createElement("input");
  spine.type = "number"; spine.min = 5; spine.max = 80; spine.value = state.project.spine_width_mm;
  spine.addEventListener("change", () => {
    state.project.spine_width_mm = Math.max(5, Math.min(80, +spine.value));
    scheduleSave(); render();
  });
  mk("Rückenbreite (mm)", spine);
  const st = document.createElement("input");
  st.type = "text"; st.value = cover.spine_text || "";
  st.placeholder = "Text für den Buchrücken";
  st.addEventListener("input", () => { cover.spine_text = st.value; scheduleSave(); });
  mk("Buchrücken-Text", st);
  const bg = document.createElement("input");
  bg.type = "color"; bg.value = cover.bg_color || "#ffffff";
  bg.addEventListener("input", () => { cover.bg_color = bg.value; scheduleSave(); render(); });
  mk("Hintergrundfarbe", bg);
  const addText = document.createElement("button");
  addText.textContent = "Textfeld auf Umschlag";
  addText.addEventListener("click", () => {
    cover.texts = cover.texts || [];
    cover.texts.push({
      x: state.project.spine_width_mm + COVER_BLEED + 40, y: 80, w: 200, h: 30,
      text: "Dein Text", size: 24, color: "#111111", align: "center",
      bold: false, font: "sans", rotation: 0,
    });
    state.selected = { type: "text", idx: cover.texts.length - 1 };
    scheduleSave(); render();
  });
  body.appendChild(addText);
  const back = document.createElement("button");
  back.textContent = "Zurück zum Buch";
  back.style.marginTop = "14px";
  back.addEventListener("click", () => { state.mode = "book"; render(); });
  body.appendChild(back);
}

/* ---------- Aktionen ---------- */
async function openFolder() {
  const path = $("#folder-input").value.trim();
  if (!path) return;
  const res = await fetch("/api/open", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    alert(err.detail || "Ordner konnte nicht geöffnet werden");
    return;
  }
  const data = await res.json();
  state.project = data.project;
  state.images = data.images;
  state.spreadIdx = 0;
  state.mode = "book";
  render();
}

$("#btn-open").addEventListener("click", openFolder);
$("#folder-input").addEventListener("keydown", (e) => { if (e.key === "Enter") openFolder(); });

$("#btn-prev").addEventListener("click", () => {
  if (state.spreadIdx > 0) { state.spreadIdx--; state.selected = null; render(); }
});
$("#btn-next").addEventListener("click", () => {
  if (state.spreadIdx < state.project.spreads.length - 1) { state.spreadIdx++; state.selected = null; render(); }
});

$("#sel-layout").addEventListener("change", (e) => {
  const spread = currentSpread();
  spread.layout = e.target.value;
  if (spread.layout === "pages" && !spread.page_layouts.right) {
    spread.page_layouts = { left: "empty", right: "two" };
  }
  syncSlots(spread);
  scheduleSave(); render();
});

function syncSlots(spread) {
  const defs = spreadSlotDefs(spread);
  const old = {};
  for (const s of spread.slots) old[s.key] = s;
  spread.slots = defs.map((d) => ({
    key: d.key, kind: d.kind, page: d.page,
    rect: null, custom_rect: false,
    image: old[d.key]?.image || null,
    crop: old[d.key]?.crop || { fx: 0.5, fy: 0.5, zoom: 1 },
  }));
}

for (const [id, side] of [["#sel-left", "left"], ["#sel-right", "right"]]) {
  $(id).addEventListener("change", (e) => {
    const spread = currentSpread();
    spread.page_layouts[side] = e.target.value;
    syncSlots(spread);
    scheduleSave(); render();
  });
}

$("#in-margin").addEventListener("change", (e) => {
  const spread = currentSpread();
  spread.margin_mm = Math.max(0, Math.min(60, +e.target.value || 0));
  syncSlots(spread);
  scheduleSave(); render();
});

$("#in-bgcolor").addEventListener("input", (e) => {
  currentSpread().bg_color = e.target.value;
  scheduleSave(); render();
});

$("#btn-add-spread").addEventListener("click", () => {
  state.project.spreads.push({
    id: Math.random().toString(36).slice(2, 12),
    kind: "double", layout: "pages", placement: "both",
    page_layouts: { left: "two", right: "two" },
    margin_mm: +$("#in-margin").value || 0,
    bg_color: $("#in-bgcolor").value || "#3d4147",
    bg_crop: { fx: 0.5, fy: 0.5, zoom: 1 },
    slots: [], texts: [],
  });
  state.spreadIdx = state.project.spreads.length - 1;
  state.selected = null;
  syncSlots(currentSpread());
  scheduleSave(); render();
});

$("#btn-del-spread").addEventListener("click", () => {
  if (state.project.spreads.length <= 1) return;
  state.project.spreads.splice(state.spreadIdx, 1);
  state.spreadIdx = Math.min(state.spreadIdx, state.project.spreads.length - 1);
  state.selected = null;
  scheduleSave(); render();
});

$("#btn-add-text").addEventListener("click", () => {
  if (state.mode === "cover") return renderCoverInspector($("#inspector-body"));
  const spread = currentSpread();
  spread.texts = spread.texts || [];
  spread.texts.push({
    x: BLEED + PAGE * 0.6, y: 140, w: 160, h: 30,
    text: "Dein Text", size: 18, color: "#ffffff",
    align: "left", bold: false, font: "sans", rotation: 0,
  });
  state.selected = { type: "text", idx: spread.texts.length - 1 };
  scheduleSave(); render();
});

$("#btn-cover").addEventListener("click", () => {
  state.mode = state.mode === "cover" ? "book" : "cover";
  state.selected = null;
  render();
});

$("#stage").addEventListener("click", () => {
  state.selected = null;
  render();
});

async function doExport(mode) {
  await saveNow();
  const res = await fetch("/api/export", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode }),
  });
  const data = await res.json();
  const box = $("#export-result");
  const inner = $("#export-result-inner");
  box.classList.remove("hidden");
  if (!res.ok) {
    inner.innerHTML = `<h3>Export fehlgeschlagen</h3><p>${data.detail || ""}</p>`;
    return;
  }
  const warns = data.warnings || [];
  inner.innerHTML = `
    <h3>PDF erstellt</h3>
    <p><a href="${data.download}" download>PDF herunterladen / öffnen</a></p>
    <p class="muted">${data.file}</p>
    ${warns.length ? `<h4>Hinweise (${warns.length})</h4><ul>${warns.map((w) => `<li>${w}</li>`).join("")}</ul>` : "<p>Keine Hinweise.</p>"}`;
}
$("#btn-export-print").addEventListener("click", () => doExport("print"));
$("#btn-export-view").addEventListener("click", () => doExport("view"));
$("#btn-close-export").addEventListener("click", () => $("#export-result").classList.add("hidden"));

window.addEventListener("resize", () => { if (state.project) render(); });
