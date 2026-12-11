import type {
  Cover,
  ImageSlot,
  LayoutDef,
  Preset,
  Project,
  Rect,
  Spread,
  TextElement,
} from "./types";

export const DEFAULT_PAGE_W = 210;
export const DEFAULT_PAGE_H = 210;
export const DEFAULT_BLEED = 3;

/** Freely placed frames per printed page. */
export const MAX_FREE_PER_PAGE = 5;

export function countFreeSlots(spread: Spread, side: "left" | "right", pageW: number): number {
  return spread.slots.filter(
    (slot) => slot.role === "free" && slotSide(spread, slot, pageW) === side,
  ).length;
}

export function uid(prefix: string): string {
  return `${prefix}${Math.random().toString(36).slice(2, 8)}${Date.now().toString(36).slice(-3)}`;
}

export function clone<T>(value: T): T {
  return structuredClone(value);
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("de-DE", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function spreadLabel(spread: Spread): string {
  if (spread.left_page !== null && spread.right_page !== null) {
    return `${spread.left_page}–${spread.right_page}`;
  }
  if (spread.right_page !== null) return `${spread.right_page}`;
  if (spread.left_page !== null) return `${spread.left_page}`;
  return "–";
}

export function spreadHasPage(spread: Spread, side: "left" | "right"): boolean {
  return side === "left" ? spread.left_page !== null : spread.right_page !== null;
}

export function slotSide(
  spread: Spread,
  slot: ImageSlot,
  foldX: number = DEFAULT_PAGE_W,
): "left" | "right" {
  return (slot.rect[0] + slot.rect[2]) / 2 < foldX ? "left" : "right";
}

export function findSlot(spread: Spread, slotId: string | null): ImageSlot | null {
  if (!spread || !slotId) return null;
  return spread.slots.find((slot) => slot.id === slotId) ?? null;
}

export function findText(spread: Spread, textId: string | null): TextElement | null {
  if (!spread || !textId) return null;
  return spread.texts.find((text) => text.id === textId) ?? null;
}

/* ------------------------------ Layout apply -------------------------------- */

function layoutSlots(
  def: LayoutDef | undefined,
  offset: number,
  mirror: boolean,
  pageW: number,
): ImageSlot[] {
  if (!def) return [];
  return def.slots.map((rect) => {
    const [x0, x1] = mirror ? [pageW - rect[2], pageW - rect[0]] : [rect[0], rect[2]];
    return {
      id: uid("sl"),
      rect: [x0 + offset, rect[1], x1 + offset, rect[3]] as Rect,
      photo_id: null,
      zoom: 1,
      focus_x: 0.5,
      focus_y: 0.5,
      role: "photo" as const,
      fit: "cover" as const,
    };
  });
}

/**
 * Mirrors backend `apply_page_layout`: keep photos on the affected page in
 * order, rebuild that page's photo slots from the layout template.
 */
export function applyPageLayout(
  spread: Spread,
  side: "left" | "right",
  layoutId: string,
  pageLayouts: LayoutDef[],
  pageW: number = DEFAULT_PAGE_W,
): Spread {
  const pageNo = side === "left" ? spread.left_page : spread.right_page;
  if (pageNo === null) return spread;
  const def = pageLayouts.find((layout) => layout.id === layoutId);
  if (!def) return spread;

  const oldPhotoIds = spread.slots
    .filter((slot) => slot.role === "photo" && slotSide(spread, slot, pageW) === side && slot.photo_id)
    .map((slot) => slot.photo_id as string);

  const kept = spread.slots.filter(
    (slot) => !(slot.role === "photo" && slotSide(spread, slot, pageW) === side),
  );
  const next = layoutSlots(
    def,
    side === "left" ? 0 : pageW,
    side === "right" && Boolean(def.mirror),
    pageW,
  );
  next.forEach((slot, index) => {
    if (oldPhotoIds[index]) slot.photo_id = oldPhotoIds[index];
  });

  return {
    ...spread,
    slots: [...kept, ...next],
    page_layouts: { ...spread.page_layouts, [side]: layoutId },
    spread_layout: spread.spread_layout === "hero" ? "none" : spread.spread_layout,
  };
}

export function applySpreadLayout(
  spread: Spread,
  layoutId: "none" | "hero" | "background",
  spreadLayouts: LayoutDef[],
): Spread {
  if (layoutId === "none") {
    return {
      ...spread,
      slots: spread.slots.filter((slot) => slot.role !== "background"),
      spread_layout: "none",
    };
  }
  const def = spreadLayouts.find((layout) => layout.id === layoutId);
  if (!def) return spread;
  const role = layoutId === "background" ? "background" : "photo";
  const newSlots: ImageSlot[] = def.slots.map((rect) => ({
    id: uid("sl"),
    rect: [rect[0], rect[1], rect[2], rect[3]] as Rect,
    photo_id: null,
    zoom: 1,
    focus_x: 0.5,
    focus_y: 0.5,
    role,
    fit: "cover" as const,
  }));

  if (layoutId === "hero") {
    return { ...spread, slots: newSlots, spread_layout: "hero" };
  }
  const overlay = spread.slots.filter((slot) => slot.role !== "background");
  return { ...spread, slots: [...newSlots, ...overlay], spread_layout: "background" };
}

/* -------------------------------- DPI hint ---------------------------------- */

export function effectiveDpi(
  photo: { width: number; height: number } | null | undefined,
  slot: ImageSlot | null,
): number | null {
  if (!photo || !slot) return null;
  const wMm = slot.rect[2] - slot.rect[0];
  const hMm = slot.rect[3] - slot.rect[1];
  if (wMm <= 0 || hMm <= 0) return null;
  if (slot.fit === "contain") {
    // Displayed size = whole photo fitted inside the slot (zoom scales up).
    const scale = Math.min(wMm / photo.width, hMm / photo.height) * slot.zoom;
    const dispW = photo.width * scale;
    const dispH = photo.height * scale;
    return Math.round(Math.min(photo.width / (dispW / 25.4), photo.height / (dispH / 25.4)));
  }
  const dpiX = photo.width / (wMm / 25.4);
  const dpiY = photo.height / (hMm / 25.4);
  return Math.round(Math.min(dpiX, dpiY));
}

/* ------------------------------ Cover geometry ------------------------------ */

export interface CoverGeometry {
  width_mm: number;
  height_mm: number;
  spine_mm: number;
  wrap_mm: number;
  back: Rect;
  spine: Rect;
  front: Rect;
  trim_box: Rect;
  barcode: Rect | null;
}

export function spineMm(preset: Preset, pageCount: number, override: number | null): number {
  if (override !== null && Number.isFinite(override)) return Math.round(override * 100) / 100;
  const settings = preset.cover.spine;
  let value: number;
  if (settings.mode === "fixed" && settings.fixed_mm) value = settings.fixed_mm;
  else value = (pageCount / 2) * settings.sheet_thickness_mm + settings.board_allowance_mm;
  return (
    Math.round(
      Math.min(settings.max_spine_mm, Math.max(settings.min_spine_mm, value)) * 100,
    ) / 100
  );
}

export function coverGeometry(
  preset: Preset,
  pageCount: number,
  override: number | null,
): CoverGeometry {
  const [trimW, trimH] = preset.trim_mm;
  const wrap = preset.cover.wrap_mm;
  const spine = spineMm(preset, pageCount, override);
  const width = 2 * trimW + spine + 2 * wrap;
  const height = trimH + 2 * wrap;
  const back: Rect = [wrap, wrap, wrap + trimW, wrap + trimH];
  const spineRect: Rect = [wrap + trimW, wrap, wrap + trimW + spine, wrap + trimH];
  const front: Rect = [wrap + trimW + spine, wrap, wrap + 2 * trimW + spine, wrap + trimH];
  const trimBox: Rect = [wrap, wrap, wrap + 2 * trimW + spine, wrap + trimH];
  let barcode: Rect | null = null;
  if (preset.cover.barcode.enabled) {
    const b = preset.cover.barcode;
    barcode = [
      back[2] - b.margin_mm - b.width_mm,
      back[3] - b.margin_mm - b.height_mm,
      back[2] - b.margin_mm,
      back[3] - b.margin_mm,
    ];
  }
  return { width_mm: width, height_mm: height, spine_mm: spine, wrap_mm: wrap, back, spine: spineRect, front, trim_box: trimBox, barcode };
}

/* ------------------------------- Validation --------------------------------- */

export function validPageCounts(preset: Preset): number[] {
  const out: number[] = [];
  const start = preset.min_pages;
  const step = Math.max(1, preset.page_step);
  for (let n = start; n <= preset.max_pages; n += 1) {
    if (n % step === preset.page_remainder) out.push(n);
  }
  return out;
}

/** Ensure page_count follows the preset rule (step/remainder) within bounds. */
export function normalizePageCount(preset: Preset, value: number): number {
  const step = Math.max(1, preset.page_step);
  let next = value;
  if (next < preset.min_pages) next = preset.min_pages;
  if (next > preset.max_pages) next = preset.max_pages;
  while (next % step !== preset.page_remainder && next < preset.max_pages) next += 1;
  if (next % step !== preset.page_remainder) {
    while (next % step !== preset.page_remainder && next > preset.min_pages) next -= 1;
  }
  return next;
}

export function defaultCover(title: string): Cover {
  return {
    front_photo_id: null,
    back_photo_id: null,
    spine_photo_id: null,
    background_photo_id: null,
    title,
    subtitle: "",
    spine_text: "",
    title_color: "#ffffff",
    text_color: "#ffffff",
  };
}

export function projectPreset(project: Project | null, presets: Preset[]): Preset | null {
  if (!project) return null;
  return presets.find((preset) => preset.id === project.preset_id) ?? null;
}

export function touchProject(project: Project): Project {
  return { ...project, updated_at: new Date().toISOString() };
}
