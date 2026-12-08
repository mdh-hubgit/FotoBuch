import type {
  AppInfo,
  AppSettings,
  CoverSettings,
  DirectoryPickResult,
  ExportJob,
  ExportKind,
  LayoutsResponse,
  PhotoAsset,
  PreflightReport,
  Preset,
  Project,
  ProjectSummary,
} from "./types";

const BASE = "/api";

export class ApiError extends Error {
  status: number;
  /** Raw `detail` value from the backend, when the response contained one. */
  detail?: unknown;
  constructor(message: string, status = 0, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function readableDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") {
          const record = item as Record<string, unknown>;
          if (typeof record.message === "string" && record.message) return record.message;
          if (typeof record.msg === "string" && record.msg) return record.msg;
        }
        return null;
      })
      .filter((item): item is string => Boolean(item));
    if (messages.length) return messages.join(" ");
  }
  if (detail && typeof detail === "object") {
    const record = detail as Record<string, unknown>;
    if (typeof record.message === "string" && record.message) return record.message;
    if (typeof record.detail === "string" && record.detail) return record.detail;
    try {
      return JSON.stringify(detail);
    } catch {
      return fallback;
    }
  }
  return fallback;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch {
    throw new ApiError("Backend nicht erreichbar (127.0.0.1:8000).", 0);
  }
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    let detail: unknown;
    try {
      const text = await response.text();
      if (text) {
        let parsed: unknown;
        try {
          parsed = JSON.parse(text) as unknown;
        } catch {
          detail = text.slice(0, 300);
        }
        if (parsed !== undefined && parsed !== null) {
          if (typeof parsed === "object" && "detail" in (parsed as Record<string, unknown>)) {
            detail = (parsed as Record<string, unknown>).detail;
          } else {
            detail = parsed;
          }
        }
        message = readableDetail(detail, message);
      }
    } catch {
      /* ignore */
    }
    throw new ApiError(message, response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("json")) {
    return (await response.text()) as unknown as T;
  }
  return (await response.json()) as T;
}

function normalizeList<T>(data: unknown, key: string): T[] {
  if (Array.isArray(data)) return data as T[];
  if (data && typeof data === "object") {
    const record = data as Record<string, unknown>;
    if (Array.isArray(record[key])) return record[key] as T[];
    if (key !== "items" && Array.isArray(record.items)) return record.items as T[];
  }
  return [];
}

/* ---------------------------------- Health ---------------------------------- */

export function getHealth(): Promise<{ status: string }> {
  return request<{ status: string }>("/health");
}

/* --------------------------------- Presets ---------------------------------- */

const DEFAULT_COVER: CoverSettings = {
  wrap_mm: 15,
  bleed_mm: 0,
  spine: {
    mode: "formula",
    sheet_thickness_mm: 0.2,
    board_allowance_mm: 4,
    min_spine_mm: 6,
    max_spine_mm: 40,
    fixed_mm: null,
    verified: false,
    note: "",
  },
  barcode: {
    enabled: true,
    width_mm: 45,
    height_mm: 30,
    margin_mm: 10,
    note: "",
  },
};

const PRESET_DEFAULTS: Preset = {
  id: "",
  provider: "CEWE",
  product: "Fotobuch",
  format_label: "20 × 20 cm",
  trim_mm: [200, 200],
  bleed_mm: 3,
  safe_mm: 5,
  gutter_mm: 10,
  min_pages: 26,
  max_pages: 202,
  default_pages: 26,
  page_step: 4,
  page_remainder: 2,
  first_page_side: "right",
  color_policy: "srgb",
  icc_profile: "sRGB.icc",
  pdf_version: "1.3",
  min_dpi: 90,
  recommended_dpi: 300,
  crop_marks: false,
  page_mode: "single",
  hardcover: true,
  legacy: false,
  cover: DEFAULT_COVER,
  notes: [],
};

function normalizePreset(value: Partial<Preset>): Preset | null {
  if (!value || typeof value.id !== "string" || !value.id) return null;
  const cover = (value.cover ?? {}) as Partial<CoverSettings>;
  return {
    ...PRESET_DEFAULTS,
    ...value,
    id: value.id,
    cover: {
      ...DEFAULT_COVER,
      ...cover,
      spine: { ...DEFAULT_COVER.spine, ...(cover.spine ?? {}) },
      barcode: { ...DEFAULT_COVER.barcode, ...(cover.barcode ?? {}) },
    },
  } as Preset;
}

export async function getPresets(): Promise<Preset[]> {
  const data = await request<unknown>("/presets");
  const list = normalizeList<Partial<Preset>>(data, "presets");
  return list.map(normalizePreset).filter((preset): preset is Preset => preset !== null);
}

export function getPreset(id: string): Promise<Preset> {
  return request<Preset>(`/presets/${encodeURIComponent(id)}`).then(
    (preset) => normalizePreset(preset) ?? (preset as Preset),
  );
}

/* --------------------------------- Layouts ---------------------------------- */

export function getLayouts(presetId?: string): Promise<LayoutsResponse> {
  const query = presetId ? `?preset_id=${encodeURIComponent(presetId)}` : "";
  return request<LayoutsResponse>(`/layouts${query}`);
}

/* -------------------------------- Projects ---------------------------------- */

export async function listProjects(): Promise<ProjectSummary[]> {
  const data = await request<unknown>("/projects");
  return normalizeList<ProjectSummary>(data, "projects");
}

export function getProject(id: string): Promise<Project> {
  return request<Project>(`/projects/${encodeURIComponent(id)}`);
}

export function createProject(payload: {
  title: string;
  preset_id: string;
  page_count: number;
  parent_dir?: string;
  folder_name?: string;
}): Promise<Project> {
  return request<Project>("/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deleteProject(id: string): Promise<void> {
  return request<void>(`/projects/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function revealProject(id: string): Promise<void> {
  return request<void>(`/projects/${encodeURIComponent(id)}/reveal`, { method: "POST" });
}

/* -------------------------------- Library ---------------------------------- */

export function importLibraryProject(path: string): Promise<ProjectSummary> {
  return request<ProjectSummary>("/library/import", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
}

export function relocateProject(id: string, path: string): Promise<ProjectSummary> {
  return request<ProjectSummary>(`/library/${encodeURIComponent(id)}/relocate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
}

/* -------------------------------- Settings --------------------------------- */

export function getSettings(): Promise<AppSettings> {
  return request<AppSettings>("/settings");
}

export function updateSettings(last_parent_dir: string | null): Promise<AppSettings> {
  return request<AppSettings>("/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ last_parent_dir }),
  });
}

export function pickDirectory(payload: {
  start_dir?: string;
  title?: string;
}): Promise<DirectoryPickResult> {
  return request<DirectoryPickResult>("/system/pick-directory", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

/* ------------------------------- Application ------------------------------- */

export function getAppInfo(): Promise<AppInfo> {
  return request<AppInfo>("/app-info");
}

export function shutdownApp(): Promise<{ ok: true }> {
  return request<{ ok: true }>("/shutdown", { method: "POST" });
}

export function saveProject(id: string, project: Project): Promise<Project> {
  return request<Project>(`/projects/${encodeURIComponent(id)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(project),
  });
}

export function addPages(id: string, count = 4): Promise<Project> {
  return request<Project>(`/projects/${encodeURIComponent(id)}/pages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ count }),
  });
}

export function insertPages(id: string, afterSpread: number, count = 4): Promise<Project> {
  return request<Project>(`/projects/${encodeURIComponent(id)}/pages/insert`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ after_spread: afterSpread, count }),
  });
}

export function deletePages(id: string, startSpread: number, count = 4): Promise<Project> {
  return request<Project>(`/projects/${encodeURIComponent(id)}/pages/delete`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ start_spread: startSpread, count }),
  });
}

/* ---------------------------------- Photos ---------------------------------- */

export async function listPhotos(projectId: string): Promise<PhotoAsset[]> {
  const data = await request<unknown>(`/projects/${encodeURIComponent(projectId)}/photos`);
  return normalizeList<PhotoAsset>(data, "photos");
}

export function uploadPhoto(projectId: string, file: File): Promise<PhotoAsset> {
  const form = new FormData();
  form.append("file", file, file.name);
  return request<PhotoAsset>(`/projects/${encodeURIComponent(projectId)}/photos`, {
    method: "POST",
    body: form,
  });
}

export function thumbnailUrl(projectId: string, photoId: string): string {
  return `${BASE}/projects/${encodeURIComponent(projectId)}/photos/${encodeURIComponent(photoId)}/thumbnail`;
}

export function photoFileUrl(projectId: string, photoId: string): string {
  return `${BASE}/projects/${encodeURIComponent(projectId)}/photos/${encodeURIComponent(photoId)}/file`;
}

export function previewUrl(projectId: string, spreadIndex: number, width = 1200): string {
  return `${BASE}/projects/${encodeURIComponent(projectId)}/preview/${spreadIndex}?width=${width}`;
}

/* -------------------------------- Preflight --------------------------------- */

export function runPreflight(projectId: string): Promise<PreflightReport> {
  return request<PreflightReport>(`/projects/${encodeURIComponent(projectId)}/preflight`, {
    method: "POST",
  });
}

/* ---------------------------------- Export ---------------------------------- */

export function startExport(
  projectId: string,
  kind: ExportKind = "print",
): Promise<{ job_id: string }> {
  const suffix = kind === "flipbook" ? "?kind=flipbook" : "";
  return request<{ job_id: string }>(
    `/projects/${encodeURIComponent(projectId)}/export${suffix}`,
    { method: "POST" },
  );
}

export function getExportJob(projectId: string, jobId: string): Promise<ExportJob> {
  return request<ExportJob>(
    `/projects/${encodeURIComponent(projectId)}/export/${encodeURIComponent(jobId)}`,
  );
}

export function exportDownloadUrl(projectId: string, jobId: string): string {
  return `${BASE}/projects/${encodeURIComponent(projectId)}/export/${encodeURIComponent(jobId)}/download`;
}

export function exportJobIdFrom(data: unknown): string | null {
  if (!data || typeof data !== "object") return null;
  const record = data as Record<string, unknown>;
  if (typeof record.job_id === "string") return record.job_id;
  if (typeof record.id === "string") return record.id;
  return null;
}
