export type Rect = [number, number, number, number];

export type SlotRole = "photo" | "background" | "free";
/** "cover" = cropped/filled (Ausschnitt), "contain" = whole photo visible. */
export type SlotFit = "cover" | "contain";
export type SpreadLayout = "none" | "hero" | "background";
export type TextFont = "sans" | "serif";
export type TextAlign = "left" | "center" | "right";
export type TextVAlign = "top" | "middle" | "bottom";
export type TextWeight = "normal" | "bold";
export type ExportKind = "print" | "flipbook";

export interface ImageSlot {
  id: string;
  rect: Rect;
  photo_id: string | null;
  zoom: number;
  focus_x: number;
  focus_y: number;
  role: SlotRole;
  fit: SlotFit;
}

export interface TextElement {
  id: string;
  rect: Rect;
  content: string;
  font: TextFont;
  size_pt: number;
  line_height: number;
  color: string;
  align: TextAlign;
  valign: TextVAlign;
  weight: TextWeight;
  italic: boolean;
}

export interface PageLayouts {
  left: string;
  right: string;
}

export interface Spread {
  id: string;
  left_page: number | null;
  right_page: number | null;
  page_layouts: PageLayouts;
  spread_layout: SpreadLayout;
  slots: ImageSlot[];
  texts: TextElement[];
}

export interface Cover {
  front_photo_id: string | null;
  back_photo_id: string | null;
  spine_photo_id: string | null;
  background_photo_id: string | null;
  title: string;
  subtitle: string;
  spine_text: string;
  title_color: string;
  text_color: string;
}

export interface Project {
  schema_version: number;
  id: string;
  title: string;
  preset_id: string;
  page_count: number;
  created_at: string;
  updated_at: string;
  spine_override_mm: number | null;
  spreads: Spread[];
  cover: Cover;
}

export interface ProjectSummary {
  id: string;
  title: string;
  preset_id: string;
  page_count: number;
  updated_at: string;
  cover_thumb_url: string | null;
  /** Absolute path of the book folder, if the library knows it. */
  path: string | null;
  /** Parent folder of the book folder, if known. */
  location: string | null;
  /** True when the book folder is no longer available on disk. */
  missing: boolean;
}

export interface AppSettings {
  default_parent_dir: string;
  last_parent_dir: string | null;
}

export interface AppInfo {
  desktop: boolean;
  version: string;
  books_dir: string;
}

export interface DirectoryPickResult {
  path: string | null;
  cancelled: boolean;
}

export interface LibraryImportRequest {
  path: string;
}

export interface LibraryRelocateRequest {
  path: string;
}

export interface PhotoAsset {
  id: string;
  filename: string;
  original_name: string;
  width: number;
  height: number;
  mime: string;
  bytes: number;
  sha256: string;
  created_at: string;
}

export interface SpineSettings {
  mode: "formula" | "fixed";
  sheet_thickness_mm: number;
  board_allowance_mm: number;
  min_spine_mm: number;
  max_spine_mm: number;
  fixed_mm: number | null;
  verified: boolean;
  note: string;
}

export interface BarcodeSettings {
  enabled: boolean;
  width_mm: number;
  height_mm: number;
  margin_mm: number;
  note: string;
}

export interface CoverSettings {
  wrap_mm: number;
  bleed_mm: number;
  spine: SpineSettings;
  barcode: BarcodeSettings;
}

export interface Preset {
  id: string;
  provider: string;
  product: string;
  format_label: string;
  trim_mm: [number, number];
  bleed_mm: number;
  safe_mm: number;
  gutter_mm: number;
  min_pages: number;
  max_pages: number;
  default_pages: number;
  page_step: number;
  page_remainder: number;
  first_page_side: "left" | "right";
  color_policy: "srgb" | "cmyk";
  icc_profile: string;
  pdf_version: string;
  min_dpi: number;
  recommended_dpi: number;
  crop_marks: boolean;
  page_mode: "single" | "spread";
  hardcover: boolean;
  legacy: boolean;
  cover: CoverSettings;
  notes: string[];
}

export interface LayoutDef {
  id: string;
  label: string;
  scope: "page" | "spread";
  mode?: "none" | "replace" | "background";
  mirror?: boolean;
  slots: number[][];
}

export interface LayoutsResponse {
  page: LayoutDef[];
  spread: LayoutDef[];
}

export interface PreflightIssue {
  severity: "error" | "warning" | "info";
  code: string;
  message: string;
  spread_index: number | null;
  element_id: string | null;
}

export interface PreflightReport {
  ok: boolean;
  errors: PreflightIssue[];
  warnings: PreflightIssue[];
  infos: PreflightIssue[];
  stats: Record<string, number | string>;
}

export type ExportStatus = "queued" | "running" | "done" | "error";

export interface ExportJob {
  id: string;
  status: ExportStatus;
  progress: number;
  message: string;
  error: string | null;
  files: string[];
}

export type Selection =
  | { kind: "slot"; id: string }
  | { kind: "text"; id: string }
  | null;

export type InspectorTab = "layout" | "image" | "text" | "page" | "cover" | "preflight";
