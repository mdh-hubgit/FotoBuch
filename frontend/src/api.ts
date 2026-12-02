import type {
  CoverSettings,
  ExportJob,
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
  constructor(message: string, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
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
    let detail = `${response.status} ${response.statusText}`;
    try {
      const text = await response.text();
      if (text) {
        try {
          const data = JSON.parse(text) as { detail?: unknown };
          if (typeof data.detail === "string") detail = data.detail;
          else if (data.detail) detail = JSON.stringify(data.detail);
        } catch {
          detail = text.slice(0, 300);
        }
      }
    } catch {
      /* ignore */
    }
    throw new ApiError(detail, response.status);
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
  format_label: "30 × 30 cm",
  trim_mm: [300, 300],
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

export function getLayouts(): Promise<LayoutsResponse> {
  return request<LayoutsResponse>("/layouts");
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
}): Promise<Project> {
  return request<Project>("/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function saveProject(id: string, project: Project): Promise<Project> {
  return request<Project>(`/projects/${encodeURIComponent(id)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(project),
  });
}

export function deleteProject(id: string): Promise<void> {
  return request<void>(`/projects/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export function addPages(id: string, count = 4): Promise<Project> {
  return request<Project>(`/projects/${encodeURIComponent(id)}/pages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ count }),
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

export function startExport(projectId: string): Promise<{ job_id: string }> {
  return request<{ job_id: string }>(`/projects/${encodeURIComponent(projectId)}/export`, {
    method: "POST",
  });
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
