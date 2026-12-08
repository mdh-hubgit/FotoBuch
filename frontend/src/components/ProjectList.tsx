import { useEffect, useMemo, useState } from "react";
import {
  ApiError,
  createProject,
  deleteProject,
  getPresets,
  getSettings,
  importLibraryProject,
  listProjects,
  pickDirectory,
  relocateProject,
  revealProject,
  updateSettings,
} from "../api";
import type { AppSettings, Preset, ProjectSummary } from "../types";
import { formatDate, validPageCounts } from "../utils";

interface Props {
  onOpen: (id: string) => void;
}

const FALLBACK_PARENT = "~/Fotobuecher";
const UMLAUT_MAP: Record<string, string> = {
  ä: "ae",
  ö: "oe",
  ü: "ue",
  ß: "ss",
  Ä: "Ae",
  Ö: "Oe",
  Ü: "Ue",
};

function defaultParent(settings: AppSettings | null): string {
  return settings?.last_parent_dir || settings?.default_parent_dir || FALLBACK_PARENT;
}

function sanitizeFolderName(value: string): string {
  return value
    .replace(/[äöüßÄÖÜ]/g, (char) => UMLAUT_MAP[char] ?? char)
    .replace(/[\\/]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 80);
}

function folderNameFromTitle(title: string): string {
  return sanitizeFolderName(title) || "Mein Fotobuch";
}

function joinPath(parent: string, folder: string): string {
  const cleanParent = parent.trim().replace(/[\\/]+$/, "");
  if (!cleanParent) return folder;
  const separator = cleanParent.includes("\\") && !cleanParent.includes("/") ? "\\" : "/";
  return `${cleanParent}${separator}${folder}`;
}

function conflictProjectId(detail: unknown): string | null {
  if (!detail || typeof detail !== "object") return null;
  const record = detail as Record<string, unknown>;
  return typeof record.existing_project_id === "string" ? record.existing_project_id : null;
}

function errorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

function CoverThumb({ summary, large }: { summary: ProjectSummary; large?: boolean }) {
  const [failed, setFailed] = useState(false);
  if (summary.cover_thumb_url && !failed) {
    return (
      <img
        className={large ? "cover-thumb large" : "cover-thumb"}
        src={summary.cover_thumb_url}
        alt=""
        onError={() => setFailed(true)}
      />
    );
  }
  return (
    <div className={large ? "cover-thumb fallback large" : "cover-thumb fallback"}>
      <span>{summary.title.slice(0, 1).toUpperCase() || "F"}</span>
    </div>
  );
}

export default function ProjectList({ onOpen }: Props) {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [presetError, setPresetError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [busy, setBusy] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [conflictId, setConflictId] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [presetId, setPresetId] = useState("");
  const [pageCount, setPageCount] = useState(26);
  const [storageMode, setStorageMode] = useState<"default" | "custom">("default");
  const [customParentDir, setCustomParentDir] = useState("");
  const [folderName, setFolderName] = useState("");
  const [folderEdited, setFolderEdited] = useState(false);
  const [pickBusy, setPickBusy] = useState(false);
  const [importBusy, setImportBusy] = useState(false);
  const [busyProjectId, setBusyProjectId] = useState<string | null>(null);

  const selectablePresets = useMemo(
    () =>
      presets.some((preset) => !preset.legacy)
        ? presets.filter((preset) => !preset.legacy)
        : presets,
    [presets],
  );

  const load = async () => {
    setLoading(true);
    setError(null);
    setPresetError(null);
    const [projectsResult, presetsResult, settingsResult] = await Promise.allSettled([
      listProjects(),
      getPresets(),
      getSettings(),
    ]);
    if (projectsResult.status === "fulfilled") {
      setProjects(projectsResult.value);
    } else {
      setError(
        projectsResult.reason instanceof ApiError
          ? projectsResult.reason.message
          : "Projekte konnten nicht geladen werden.",
      );
    }
    if (presetsResult.status === "fulfilled") {
      setPresets(presetsResult.value);
    } else {
      setPresetError(
        presetsResult.reason instanceof ApiError
          ? presetsResult.reason.message
          : "Presets konnten nicht geladen werden.",
      );
    }
    if (settingsResult.status === "fulfilled") {
      setSettings(settingsResult.value);
    }
    setLoading(false);
  };

  const refreshProjects = async () => {
    try {
      setProjects(await listProjects());
    } catch (err) {
      setActionError(errorMessage(err, "Projekte konnten nicht aktualisiert werden."));
    }
  };

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    if (!showCreate) return;
    setCreateError(null);
    setConflictId(null);
    if (selectablePresets.length) {
      const active =
        selectablePresets.find((preset) => preset.id === presetId) ?? selectablePresets[0];
      setPresetId(active.id);
      setPageCount(active.default_pages || 26);
      setTitle((current) => current || "Mein Fotobuch");
    }
  }, [showCreate, selectablePresets]);

  const activePreset = useMemo(
    () =>
      selectablePresets.find((preset) => preset.id === presetId) ??
      selectablePresets[0] ??
      null,
    [selectablePresets, presetId],
  );
  const pageOptions = useMemo(
    () => (activePreset ? validPageCounts(activePreset) : []),
    [activePreset],
  );

  const parentDir =
    storageMode === "default" ? defaultParent(settings) : customParentDir.trim();
  const trimmedFolderName = sanitizeFolderName(folderName);
  const previewPath = joinPath(parentDir, trimmedFolderName || "Ordnername");
  const canSubmit = Boolean(!busy && activePreset && parentDir && trimmedFolderName);

  const openCreate = () => {
    const initialTitle = "Mein Fotobuch";
    setTitle(initialTitle);
    setFolderName(folderNameFromTitle(initialTitle));
    setFolderEdited(false);
    setStorageMode("default");
    setCustomParentDir(defaultParent(settings));
    setCreateError(null);
    setConflictId(null);
    if (selectablePresets.length) {
      setPresetId(selectablePresets[0].id);
      setPageCount(selectablePresets[0].default_pages || 26);
    }
    setShowCreate(true);
  };

  const handlePresetChange = (id: string) => {
    setPresetId(id);
    const preset = presets.find((item) => item.id === id);
    if (preset) setPageCount(preset.default_pages || preset.min_pages);
  };

  const handleTitleChange = (value: string) => {
    setTitle(value);
    if (!folderEdited) setFolderName(folderNameFromTitle(value));
  };

  const handleFolderNameChange = (value: string) => {
    setFolderEdited(true);
    setFolderName(value.replace(/[\\/]/g, ""));
  };


  const handleChooseParent = async () => {
    setPickBusy(true);
    setCreateError(null);
    try {
      const result = await pickDirectory({
        start_dir: customParentDir.trim() || defaultParent(settings),
        title: "Speicherordner auswählen",
      });
      if (!result.cancelled && result.path) {
        setStorageMode("custom");
        setCustomParentDir(result.path);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 501) {
        setCreateError(
          "Der native Ordnerdialog ist nicht verfügbar. Bitte den Pfad manuell eingeben.",
        );
      } else {
        setCreateError(errorMessage(err, "Ordner konnte nicht ausgewählt werden."));
      }
    } finally {
      setPickBusy(false);
    }
  };

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!activePreset) return;
    if (!parentDir || !trimmedFolderName) {
      setCreateError("Bitte Speicherort und Ordnername angeben.");
      return;
    }
    setBusy(true);
    setCreateError(null);
    setConflictId(null);
    try {
      const project = await createProject({
        title: title.trim() || "Mein Fotobuch",
        preset_id: activePreset.id,
        page_count: pageCount,
        parent_dir: parentDir,
        folder_name: trimmedFolderName,
      });
      try {
        const saved = await updateSettings(parentDir);
        setSettings(saved);
      } catch {
        setSettings((current) =>
          current ? { ...current, last_parent_dir: parentDir } : current,
        );
      }
      onOpen(project.id);
    } catch (err) {
      setCreateError(errorMessage(err, "Projekt konnte nicht angelegt werden."));
      if (err instanceof ApiError && err.status === 409) {
        setConflictId(conflictProjectId(err.detail));
      }
    } finally {
      setBusy(false);
    }
  };

  const handleImport = async () => {
    setImportBusy(true);
    setActionError(null);
    try {
      let path: string | null = null;
      try {
        const result = await pickDirectory({
          start_dir: defaultParent(settings),
          title: "Bestehendes Fotobuch auswählen",
        });
        if (!result.cancelled && result.path) path = result.path;
      } catch (err) {
        if (err instanceof ApiError && err.status === 501) {
          path = window.prompt("Pfad zum Buchordner (mit project.json):");
        } else {
          throw err;
        }
      }
      if (!path || !path.trim()) return;
      await importLibraryProject(path.trim());
      await refreshProjects();
    } catch (err) {
      setActionError(errorMessage(err, "Buchordner konnte nicht importiert werden."));
    } finally {
      setImportBusy(false);
    }
  };

  const handleRelocate = async (summary: ProjectSummary) => {
    setBusyProjectId(summary.id);
    setActionError(null);
    try {
      let path: string | null = null;
      try {
        const result = await pickDirectory({
          start_dir: summary.location || defaultParent(settings),
          title: "Buchordner auswählen",
        });
        if (!result.cancelled && result.path) path = result.path;
      } catch (err) {
        if (err instanceof ApiError && err.status === 501) {
          path = window.prompt("Pfad zum Buchordner (mit project.json):");
        } else {
          throw err;
        }
      }
      if (!path || !path.trim()) return;
      await relocateProject(summary.id, path.trim());
      await refreshProjects();
    } catch (err) {
      setActionError(errorMessage(err, "Buchordner konnte nicht neu verknüpft werden."));
    } finally {
      setBusyProjectId(null);
    }
  };

  const handleReveal = async (summary: ProjectSummary) => {
    setActionError(null);
    try {
      await revealProject(summary.id);
    } catch (err) {
      setActionError(errorMessage(err, "Ordner konnte nicht im Dateimanager geöffnet werden."));
    }
  };

  const handleDelete = async (summary: ProjectSummary) => {
    if (
      !window.confirm(
        `„${summary.title}“ aus der Bibliothek entfernen? Die Dateien im Ordner bleiben erhalten.`,
      )
    ) {
      return;
    }
    try {
      await deleteProject(summary.id);
      setProjects((current) => current.filter((project) => project.id !== summary.id));
    } catch (err) {
      setActionError(errorMessage(err, "Projekt konnte nicht entfernt werden."));
    }
  };

  return (
    <div className="project-page">
      <header className="project-header">
        <div>
          <div className="brand">
            <span className="brand-mark">FS</span>
            <span>Fotobuch Studio</span>
          </div>
          <h1>Deine Fotobücher</h1>
          <p className="muted">
            CEWE Fotobuch · Hardcover · Speicherort: {defaultParent(settings)}
          </p>
        </div>
        <div className="project-header-actions">
          <button className="btn ghost" onClick={() => void load()} disabled={loading}>
            Aktualisieren
          </button>
          <button className="btn" onClick={() => void handleImport()} disabled={importBusy}>
            {importBusy ? "Wird importiert…" : "Ordner hinzufügen"}
          </button>
          <button className="btn primary" onClick={openCreate} disabled={!selectablePresets.length}>
            + Neues Fotobuch
          </button>
        </div>
      </header>

      {error && (
        <div className="banner error">
          <div>
            <strong>Backend nicht erreichbar.</strong>
            <span> {error}</span>
            <div className="muted small">
              Starte den Server mit <code>../.venv/bin/python -m uvicorn main:app</code> im
              Ordner <code>backend</code>.
            </div>
          </div>
          <button className="btn" onClick={() => void load()}>
            Erneut versuchen
          </button>
        </div>
      )}
      {actionError && <div className="banner error compact">{actionError}</div>}
      {presetError && !error && (
        <div className="banner warning">
          Presets konnten nicht geladen werden: {presetError}
        </div>
      )}

      {loading ? (
        <div className="empty-state">
          <div className="spinner" />
          <p>Projekte werden geladen…</p>
        </div>
      ) : projects.length === 0 ? (
        error ? null : (
          <div className="empty-state">
            <div className="empty-illustration">📖</div>
            <h2>Noch kein Fotobuch</h2>
            <p className="muted">
              Lege dein erstes Buch an und gestalte 26 Seiten in wenigen Minuten. Neue Bücher
              werden standardmäßig in <code>{defaultParent(settings)}</code> gespeichert.
            </p>
            <button className="btn primary" onClick={openCreate} disabled={!selectablePresets.length}>
              Fotobuch anlegen
            </button>
            <button className="btn ghost" onClick={() => void handleImport()} disabled={importBusy}>
              Bestehenden Ordner hinzufügen
            </button>
          </div>
        )
      ) : (
        <div className="project-grid">
          {projects.map((summary) => {
            const missing = summary.missing;
            const busyHere = busyProjectId === summary.id;
            return (
              <article
                key={summary.id}
                className={`project-card${missing ? " missing" : ""}`}
                onClick={() => {
                  if (missing) void handleRelocate(summary);
                  else onOpen(summary.id);
                }}
                tabIndex={0}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    if (missing) void handleRelocate(summary);
                    else onOpen(summary.id);
                  }
                }}
              >
                <CoverThumb summary={summary} large />
                {missing && <span className="missing-badge">Ordner fehlt</span>}
                {!missing && (
                  <button
                    className="icon-btn folder-card"
                    title="Im Dateimanager öffnen"
                    aria-label="Im Dateimanager öffnen"
                    onClick={(event) => {
                      event.stopPropagation();
                      void handleReveal(summary);
                    }}
                  >
                    📁
                  </button>
                )}
                <div className="project-card-body">
                  <h3>{summary.title}</h3>
                  <div className="project-meta">
                    <span>{summary.page_count} Seiten</span>
                    <span>·</span>
                    <span>{formatDate(summary.updated_at)}</span>
                  </div>
                  {(summary.path || summary.location) && (
                    <div
                      className="project-path"
                      title={summary.path ?? summary.location ?? undefined}
                    >
                      {summary.path ?? summary.location}
                    </div>
                  )}
                  {missing && (
                    <button
                      className="btn small relocate-card"
                      disabled={busyHere}
                      onClick={(event) => {
                        event.stopPropagation();
                        void handleRelocate(summary);
                      }}
                    >
                      {busyHere ? "Wird gesucht…" : "Ordner suchen"}
                    </button>
                  )}
                </div>
                <button
                  className="icon-btn delete-card"
                  title="Aus der Bibliothek entfernen"
                  aria-label="Aus der Bibliothek entfernen"
                  onClick={(event) => {
                    event.stopPropagation();
                    void handleDelete(summary);
                  }}
                >
                  ✕
                </button>
              </article>
            );
          })}
        </div>
      )}

      {showCreate && (
        <div className="modal-backdrop" onClick={() => !busy && setShowCreate(false)}>
          <form
            className="modal create-modal"
            onClick={(event) => event.stopPropagation()}
            onSubmit={handleCreate}
          >
            <div className="modal-head">
              <h2>Neues Fotobuch</h2>
              <button
                type="button"
                className="icon-btn"
                onClick={() => setShowCreate(false)}
                disabled={busy}
                aria-label="Schließen"
              >
                ✕
              </button>
            </div>
            <label className="field">
              <span>Titel</span>
              <input
                autoFocus
                value={title}
                maxLength={120}
                onChange={(event) => handleTitleChange(event.target.value)}
                placeholder="Sommer 2026"
              />
            </label>
            <label className="field">
              <span>Preset</span>
              <select value={presetId} onChange={(event) => handlePresetChange(event.target.value)}>
                {selectablePresets.map((preset) => (
                  <option key={preset.id} value={preset.id}>
                    {preset.provider} · {preset.product}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Seitenzahl</span>
              <select
                value={pageCount}
                onChange={(event) => setPageCount(Number(event.target.value))}
              >
                {pageOptions.map((count) => (
                  <option key={count} value={count}>
                    {count} Seiten
                  </option>
                ))}
              </select>
            </label>

            <fieldset className="storage-section">
              <legend>Speicherort</legend>
              <label className={`storage-option${storageMode === "default" ? " active" : ""}`}>
                <input
                  type="radio"
                  name="storage-mode"
                  value="default"
                  checked={storageMode === "default"}
                  onChange={() => setStorageMode("default")}
                />
                <span className="storage-option-body">
                  <span className="storage-option-title">Standardordner</span>
                  <span className="storage-option-note">Standard: {defaultParent(settings)}</span>
                </span>
              </label>
              <label className={`storage-option${storageMode === "custom" ? " active" : ""}`}>
                <input
                  type="radio"
                  name="storage-mode"
                  value="custom"
                  checked={storageMode === "custom"}
                  onChange={() => {
                    setStorageMode("custom");
                    if (!customParentDir) setCustomParentDir(defaultParent(settings));
                  }}
                />
                <span className="storage-option-body">
                  <span className="storage-option-title">Eigener Ordner</span>
                </span>
              </label>
              {storageMode === "custom" && (
                <div className="storage-row">
                  <input
                    value={customParentDir}
                    onChange={(event) => setCustomParentDir(event.target.value)}
                    placeholder="/home/…/Fotobuecher"
                    aria-label="Speicherordner"
                  />
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void handleChooseParent()}
                    disabled={pickBusy}
                  >
                    {pickBusy ? "Öffne…" : "Ordner wählen…"}
                  </button>
                </div>
              )}
              <label className="field folder-name-field">
                <span>Ordnername</span>
                <input
                  value={folderName}
                  maxLength={80}
                  onChange={(event) => handleFolderNameChange(event.target.value)}
                  placeholder="Mein Fotobuch"
                />
              </label>
              <div className="path-preview">
                <span>Pfad</span>
                <code title={previewPath}>{previewPath}</code>
              </div>
              <p className="hint">
                Fotos werden in den Buchordner kopiert. Der Ordner kann später verschoben
                werden.
              </p>
            </fieldset>

            {activePreset && (
              <p className="hint">
                {activePreset.format_label}, {activePreset.bleed_mm} mm Beschnitt,{" "}
                {activePreset.recommended_dpi} dpi empfohlen. Seitenzahlen in{" "}
                {activePreset.page_step}er-Schritten ab {activePreset.min_pages}.
              </p>
            )}
            {createError && <div className="banner error compact">{createError}</div>}
            {conflictId && (
              <div className="create-conflict">
                <button
                  type="button"
                  className="btn small"
                  onClick={() => onOpen(conflictId)}
                >
                  Bestehendes Buch öffnen
                </button>
              </div>
            )}
            <div className="modal-actions">
              <button
                type="button"
                className="btn ghost"
                onClick={() => setShowCreate(false)}
                disabled={busy}
              >
                Abbrechen
              </button>
              <button type="submit" className="btn primary" disabled={!canSubmit}>
                {busy ? "Wird angelegt…" : "Fotobuch anlegen"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
