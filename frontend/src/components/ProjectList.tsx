import { useEffect, useMemo, useState } from "react";
import { ApiError, createProject, deleteProject, getPresets, listProjects } from "../api";
import type { Preset, ProjectSummary } from "../types";
import { formatDate, validPageCounts } from "../utils";

interface Props {
  onOpen: (id: string) => void;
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
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [presetError, setPresetError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [busy, setBusy] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [presetId, setPresetId] = useState("");
  const [pageCount, setPageCount] = useState(26);

  const load = async () => {
    setLoading(true);
    setError(null);
    setPresetError(null);
    const [projectsResult, presetsResult] = await Promise.allSettled([
      listProjects(),
      getPresets(),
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
    setLoading(false);
  };

  useEffect(() => {
    void load();
  }, []);

  useEffect(() => {
    if (!showCreate) return;
    setCreateError(null);
    if (presets.length) {
      const active = presets.find((preset) => preset.id === presetId) ?? presets[0];
      setPresetId(active.id);
      setPageCount(active.default_pages || 26);
      setTitle((current) => current || "Mein Fotobuch");
    }
  }, [showCreate, presets]);

  const activePreset = useMemo(
    () => presets.find((preset) => preset.id === presetId) ?? presets[0] ?? null,
    [presets, presetId],
  );
  const pageOptions = useMemo(
    () => (activePreset ? validPageCounts(activePreset) : []),
    [activePreset],
  );

  const openCreate = () => {
    setTitle("Mein Fotobuch");
    setCreateError(null);
    if (presets.length) {
      setPresetId(presets[0].id);
      setPageCount(presets[0].default_pages || 26);
    }
    setShowCreate(true);
  };

  const handlePresetChange = (id: string) => {
    setPresetId(id);
    const preset = presets.find((item) => item.id === id);
    if (preset) setPageCount(preset.default_pages || preset.min_pages);
  };

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!activePreset) return;
    setBusy(true);
    setCreateError(null);
    try {
      const project = await createProject({
        title: title.trim() || "Mein Fotobuch",
        preset_id: activePreset.id,
        page_count: pageCount,
      });
      onOpen(project.id);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "Projekt konnte nicht angelegt werden.");
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (summary: ProjectSummary) => {
    if (!window.confirm(`„${summary.title}“ endgültig löschen?`)) return;
    try {
      await deleteProject(summary.id);
      setProjects((current) => current.filter((project) => project.id !== summary.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Projekt konnte nicht gelöscht werden.");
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
            CEWE XL 30 × 30 cm · Hardcover · lokale Produktion
          </p>
        </div>
        <div className="project-header-actions">
          <button className="btn ghost" onClick={() => void load()} disabled={loading}>
            Aktualisieren
          </button>
          <button className="btn primary" onClick={openCreate} disabled={!presets.length}>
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
              Lege dein erstes Buch an und gestalte 26 Seiten in wenigen Minuten.
            </p>
            <button className="btn primary" onClick={openCreate} disabled={!presets.length}>
              Fotobuch anlegen
            </button>
          </div>
        )
      ) : (
        <div className="project-grid">
          {projects.map((summary) => (
            <article
              key={summary.id}
              className="project-card"
              onClick={() => onOpen(summary.id)}
              tabIndex={0}
              onKeyDown={(event) => {
                if (event.key === "Enter") onOpen(summary.id);
              }}
            >
              <CoverThumb summary={summary} large />
              <div className="project-card-body">
                <h3>{summary.title}</h3>
                <div className="project-meta">
                  <span>{summary.page_count} Seiten</span>
                  <span>·</span>
                  <span>{formatDate(summary.updated_at)}</span>
                </div>
              </div>
              <button
                className="icon-btn delete-card"
                title="Projekt löschen"
                onClick={(event) => {
                  event.stopPropagation();
                  void handleDelete(summary);
                }}
              >
                ✕
              </button>
            </article>
          ))}
        </div>
      )}

      {showCreate && (
        <div className="modal-backdrop" onClick={() => !busy && setShowCreate(false)}>
          <form className="modal create-modal" onClick={(event) => event.stopPropagation()} onSubmit={handleCreate}>
            <div className="modal-head">
              <h2>Neues Fotobuch</h2>
              <button
                type="button"
                className="icon-btn"
                onClick={() => setShowCreate(false)}
                disabled={busy}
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
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Sommer 2026"
              />
            </label>
            <label className="field">
              <span>Preset</span>
              <select value={presetId} onChange={(event) => handlePresetChange(event.target.value)}>
                {presets.map((preset) => (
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
            {activePreset && (
              <p className="hint">
                {activePreset.format_label}, {activePreset.bleed_mm} mm Beschnitt,{" "}
                {activePreset.recommended_dpi} dpi empfohlen. Seitenzahlen in{" "}
                {activePreset.page_step}er-Schritten ab {activePreset.min_pages}.
              </p>
            )}
            {createError && <div className="banner error compact">{createError}</div>}
            <div className="modal-actions">
              <button type="button" className="btn ghost" onClick={() => setShowCreate(false)} disabled={busy}>
                Abbrechen
              </button>
              <button type="submit" className="btn primary" disabled={busy || !activePreset}>
                {busy ? "Wird angelegt…" : "Fotobuch anlegen"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
