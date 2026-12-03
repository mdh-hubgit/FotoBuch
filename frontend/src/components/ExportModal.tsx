import { useEffect, useState } from "react";
import { exportDownloadUrl, getExportJob, startExport } from "../api";
import type { ExportJob, ExportKind } from "../types";

interface Props {
  projectId: string;
  onClose: () => void;
}

const KIND_TITLE: Record<ExportKind, string> = {
  print: "Druckdateien für CEWE",
  flipbook: "Flipbook für Tablet und Handy",
};

export default function ExportModal({ projectId, onClose }: Props) {
  const [kind, setKind] = useState<ExportKind | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<ExportJob | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);

  useEffect(() => {
    if (!kind) return;
    let cancelled = false;
    setJob(null);
    setJobId(null);
    setError(null);
    (async () => {
      try {
        const result = await startExport(projectId, kind);
        if (!cancelled) setJobId(result.job_id);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Export konnte nicht gestartet werden.");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId, kind, retryToken]);

  useEffect(() => {
    if (!jobId) return;
    let active = true;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const current = await getExportJob(projectId, jobId);
        if (!active) return;
        setJob(current);
        if (current.status === "done" || current.status === "error") return;
        timer = window.setTimeout(poll, 1000);
      } catch (err) {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Export-Status nicht erreichbar.");
      }
    };

    void poll();
    return () => {
      active = false;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [projectId, jobId]);

  const rawProgress = job?.progress ?? 0;
  const progress = Math.round(rawProgress <= 1 ? rawProgress * 100 : rawProgress);
  const failed = Boolean(error) || job?.status === "error";

  const reset = () => {
    setKind(null);
    setJob(null);
    setJobId(null);
    setError(null);
    setRetryToken(0);
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal export-modal" onClick={(event) => event.stopPropagation()}>
        <div className="modal-head">
          <h2>{kind ? KIND_TITLE[kind] : "Export"}</h2>
          <button className="icon-btn" onClick={onClose} title="Schließen">
            ✕
          </button>
        </div>

        {!kind && (
          <div className="export-status">
            <p className="muted small export-intro">Wähle das gewünschte Format.</p>
            <div className="export-choices">
              <button className="export-choice" type="button" onClick={() => setKind("print")}>
                <span className="export-choice-title">Druckdateien für CEWE</span>
                <span className="export-choice-text">
                  Innenseiten und Cover als druckfertige PDFs, inklusive Preflight-Prüfung.
                </span>
                <span className="export-choice-meta">PDF 1.3 · 3 mm Beschnitt · sRGB</span>
              </button>
              <button className="export-choice" type="button" onClick={() => setKind("flipbook")}>
                <span className="export-choice-title">Flipbook (HTML5)</span>
                <span className="export-choice-text">
                  Blätterbares Buch als ZIP – offline nutzbar auf Android, iPad und am Computer.
                </span>
                <span className="export-choice-meta">ZIP · WebP-Seiten · ohne Preflight</span>
              </button>
            </div>
          </div>
        )}

        {kind && (
          <div className="export-status">
            {!job && !error && (
              <>
                <div className="spinner" />
                <span>Export wird vorbereitet…</span>
              </>
            )}
            {job && (
              <>
                <div className="export-status-line">
                  <strong>
                    {job.status === "queued"
                      ? "In Warteschlange"
                      : job.status === "running"
                        ? "Wird erzeugt"
                        : job.status === "done"
                          ? "Fertig"
                          : "Fehlgeschlagen"}
                  </strong>
                  <span>{progress}%</span>
                </div>
                <div className="progress-track">
                  <div
                    className={`progress-fill${job.status === "error" ? " error" : ""}`}
                    style={{ width: `${Math.max(2, progress)}%` }}
                  />
                </div>
                <div className="muted small">
                  {job.message ||
                    (kind === "flipbook"
                      ? "Seiten werden gerendert und gepackt…"
                      : "PDFs und Preflight werden gepackt…")}
                </div>
                {job.status === "done" && (
                  <a
                    className="btn primary download-btn"
                    href={exportDownloadUrl(projectId, job.id)}
                    download
                  >
                    {kind === "flipbook" ? "Flipbook-ZIP herunterladen" : "ZIP herunterladen"}
                  </a>
                )}
                {job.files.length > 0 && (
                  <div className="export-files">
                    {job.files.map((file) => (
                      <code key={file}>{file}</code>
                    ))}
                  </div>
                )}
                {job.error && <div className="banner error compact">{job.error}</div>}
              </>
            )}
            {error && <div className="banner error compact">{error}</div>}
            {kind === "flipbook" && !failed && job?.status !== "done" && (
              <p className="muted small">Das Flipbook zeigt den aktuellen Stand ohne Preflight-Prüfung.</p>
            )}
          </div>
        )}

        <div className="modal-actions">
          {failed && (
            <button
              className="btn"
              onClick={() => {
                setRetryToken((value) => value + 1);
              }}
            >
              Erneut versuchen
            </button>
          )}
          {kind && (failed || job?.status === "done") && (
            <button className="btn" onClick={reset}>
              Andere Exportart
            </button>
          )}
          <button className="btn ghost" onClick={onClose}>
            Schließen
          </button>
        </div>
      </div>
    </div>
  );
}
