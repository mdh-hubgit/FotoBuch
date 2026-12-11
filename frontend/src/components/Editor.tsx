import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  addPages,
  ApiError,
  deletePages,
  getAppInfo,
  getLayouts,
  getPresets,
  getProject,
  insertPages,
  listPhotos,
  previewUrl,
  runPreflight,
  saveProject,
  shutdownApp,
  uploadPhoto,
} from "../api";
import type {
  AppInfo,
  Cover,
  ImageSlot,
  InspectorTab,
  LayoutsResponse,
  PhotoAsset,
  PreflightReport,
  Preset,
  Project,
  Rect,
  Selection,
  Spread,
  TextElement,
} from "../types";
import {
  applyPageLayout,
  applySpreadLayout,
  clone,
  countFreeSlots,
  findSlot,
  findText,
  MAX_FREE_PER_PAGE,
  projectPreset,
  spreadLabel,
  uid,
} from "../utils";
import ExportModal from "./ExportModal";
import Inspector from "./Inspector";
import PhotoTray from "./PhotoTray";
import SpreadCanvas from "./SpreadCanvas";

interface Props {
  projectId: string;
  onBack: () => void;
}

const FALLBACK_LAYOUTS: LayoutsResponse = {
  page: [
    { id: "blank", label: "Leer", scope: "page", slots: [] },
    { id: "single", label: "1 Foto", scope: "page", slots: [[10, 10, 200, 200]] },
    {
      id: "duo_square",
      label: "2 Fotos · Quadrat",
      scope: "page",
      mirror: true,
      slots: [
        [10, 10, 100, 100],
        [110, 110, 200, 200],
      ],
    },
    {
      id: "duo_43",
      label: "2 Fotos · 4:3",
      scope: "page",
      mirror: true,
      slots: [
        [10, 10, 130, 100],
        [80, 110, 200, 200],
      ],
    },
    {
      id: "duo_169",
      label: "2 Fotos · 16:9",
      scope: "page",
      mirror: true,
      slots: [
        [10, 10, 170, 100],
        [40, 110, 200, 200],
      ],
    },
    {
      id: "duo",
      label: "2 Fotos · Hochformat",
      scope: "page",
      slots: [
        [10, 10, 100, 200],
        [110, 10, 200, 200],
      ],
    },
    {
      id: "quad",
      label: "4 Fotos",
      scope: "page",
      slots: [
        [10, 10, 100, 100],
        [110, 10, 200, 100],
        [10, 110, 100, 200],
        [110, 110, 200, 200],
      ],
    },
  ],
  spread: [
    { id: "none", label: "Kein Spread-Layout", scope: "spread", mode: "none", slots: [] },
    {
      id: "hero",
      label: "Foto auf Doppelseite",
      scope: "spread",
      mode: "replace",
      slots: [[-3, -3, 423, 213]],
    },
    {
      id: "background",
      label: "Foto als Hintergrund",
      scope: "spread",
      mode: "background",
      slots: [[-3, -3, 423, 213]],
    },
  ],
};

type SaveStatus = "saved" | "saving" | "error";

export default function Editor({ projectId, onBack }: Props) {
  const [project, setProject] = useState<Project | null>(null);
  const [photos, setPhotos] = useState<PhotoAsset[]>([]);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [layouts, setLayouts] = useState<LayoutsResponse>(FALLBACK_LAYOUTS);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadWarning, setLoadWarning] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const [saveStatus, setSaveStatus] = useState<SaveStatus>("saved");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [spreadIndex, setSpreadIndex] = useState(0);
  const [selection, setSelection] = useState<Selection>(null);
  const [tab, setTab] = useState<InspectorTab>("layout");
  const [exportOpen, setExportOpen] = useState(false);
  const [preflight, setPreflight] = useState<PreflightReport | null>(null);
  const [preflightBusy, setPreflightBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [past, setPast] = useState<Project[]>([]);
  const [future, setFuture] = useState<Project[]>([]);
  const [zoom, setZoom] = useState(1);
  const [baseScale, setBaseScale] = useState(0.5);
  const [toast, setToast] = useState<string | null>(null);
  const [pageBusy, setPageBusy] = useState<"add" | "insert" | "delete" | null>(null);
  const [appInfo, setAppInfo] = useState<AppInfo | null>(null);
  const [quitting, setQuitting] = useState(false);
  const [quitError, setQuitError] = useState<string | null>(null);
  const [quitOverlay, setQuitOverlay] = useState(false);

  const viewportRef = useRef<HTMLDivElement | null>(null);
  const latestRef = useRef<Project | null>(null);
  const skipSaveRef = useRef(true);
  const saveRevRef = useRef(0);

  /* --------------------------------- Load ---------------------------------- */

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setLoadError(null);
    setLoadWarning(null);
    setProject(null);
    latestRef.current = null;
    setPast([]);
    setFuture([]);
    setSpreadIndex(0);
    setSelection(null);
    setPreflight(null);

    (async () => {
      try {
        const loaded = await getProject(projectId);
        if (cancelled) return;
        const [photosResult, presetsResult, layoutsResult] = await Promise.allSettled([
          listPhotos(projectId),
          getPresets(),
          getLayouts(loaded.preset_id),
        ]);
        if (cancelled) return;

        const warnings: string[] = [];
        if (photosResult.status === "fulfilled") setPhotos(photosResult.value);
        else warnings.push("Fotoliste nicht verfügbar");
        if (presetsResult.status === "fulfilled") setPresets(presetsResult.value);
        else warnings.push("Presets nicht verfügbar");
        if (layoutsResult.status === "fulfilled") {
          setLayouts(layoutsResult.value);
        } else {
          setLayouts(FALLBACK_LAYOUTS);
          warnings.push("Layout-Vorlagen nicht verfügbar (Standard verwendet)");
        }
        if (warnings.length) setLoadWarning(warnings.join(" · "));

        latestRef.current = loaded;
        skipSaveRef.current = true;
        setProject(loaded);
        setSaveStatus("saved");
        setLoading(false);
      } catch (err) {
        if (cancelled) return;
        setLoadError(
          err instanceof ApiError
            ? err.message
            : err instanceof Error
              ? err.message
              : "Projekt konnte nicht geladen werden.",
        );
        setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [projectId, reloadToken]);

  /* -------------------------------- App info -------------------------------- */

  useEffect(() => {
    let cancelled = false;
    getAppInfo()
      .then((info) => {
        if (!cancelled) setAppInfo(info);
      })
      .catch(() => {
        /* Desktop detection is optional; the editor works without it. */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  /* -------------------------------- Autosave -------------------------------- */

  useEffect(() => {
    if (!project) return;
    if (skipSaveRef.current) {
      skipSaveRef.current = false;
      return;
    }
    const revision = ++saveRevRef.current;
    setSaveStatus("saving");
    setSaveError(null);
    const timer = window.setTimeout(async () => {
      try {
        await saveProject(project.id, project);
        if (saveRevRef.current === revision) {
          setSaveStatus("saved");
        }
      } catch (err) {
        if (saveRevRef.current === revision) {
          setSaveStatus("error");
          setSaveError(err instanceof Error ? err.message : "Speichern fehlgeschlagen.");
        }
      }
    }, 700);
    return () => window.clearTimeout(timer);
  }, [project]);

  /* --------------------------------- Toast --------------------------------- */

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 3200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  /* -------------------------------- Fit scale ------------------------------- */

  useEffect(() => {
    if (loading) return;
    const element = viewportRef.current;
    if (!element) return;
    const activePreset = projectPreset(project, presets);
    const trimW = activePreset?.trim_mm?.[0] ?? 210;
    const trimH = activePreset?.trim_mm?.[1] ?? 210;
    const bleed = activePreset?.bleed_mm ?? 3;
    const spreadW = 2 * trimW + 2 * bleed;
    const spreadH = trimH + 2 * bleed;
    const update = () => {
      const rect = element.getBoundingClientRect();
      const fit = Math.min((rect.width - 72) / spreadW, (rect.height - 64) / spreadH);
      setBaseScale(Math.max(0.16, Math.min(fit, 2.4)));
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    window.addEventListener("resize", update);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", update);
    };
  }, [loading, project?.preset_id, presets]);

  /* ------------------------------- Mutation -------------------------------- */

  const commit = useCallback((updater: (current: Project) => Project, record = true) => {
    const previous = latestRef.current;
    if (!previous) return;
    const next = updater(previous);
    if (next === previous) return;
    latestRef.current = next;
    if (record) {
      setPast((items) => [...items, clone(previous)].slice(-50));
      setFuture([]);
    }
    setProject(next);
  }, []);

  const pushHistory = useCallback(() => {
    const current = latestRef.current;
    if (!current) return;
    setPast((items) => [...items, clone(current)].slice(-50));
    setFuture([]);
  }, []);

  const undo = useCallback(() => {
    const current = latestRef.current;
    const previous = past[past.length - 1];
    if (!current || !previous) return;
    setPast(past.slice(0, -1));
    setFuture((forward) => [...forward, clone(current)].slice(-50));
    latestRef.current = previous;
    setProject(previous);
    setSelection(null);
  }, [past]);

  const redo = useCallback(() => {
    const current = latestRef.current;
    const next = future[future.length - 1];
    if (!current || !next) return;
    setFuture(future.slice(0, -1));
    setPast((back) => [...back, clone(current)].slice(-50));
    latestRef.current = next;
    setProject(next);
    setSelection(null);
  }, [future]);

  const currentSpread = project?.spreads[spreadIndex] ?? project?.spreads[0] ?? null;
  const preset = useMemo(() => projectPreset(project, presets), [project, presets]);
  const spreadSizeLabel = preset
    ? `${Math.round(preset.trim_mm[0] * 2)} × ${Math.round(preset.trim_mm[1])} mm`
    : "420 × 210 mm";
  const photoMap = useMemo(() => new Map(photos.map((photo) => [photo.id, photo])), [photos]);

  const mutateSpread = (updater: (spread: Spread) => Spread, record = true) => {
    const index = spreadIndex;
    commit((current) => ({
      ...current,
      spreads: current.spreads.map((spread, i) => (i === index ? updater(spread) : spread)),
    }), record);
  };

  const selectionSlot = currentSpread
    ? findSlot(currentSpread, selection?.kind === "slot" ? selection.id : null)
    : null;
  const selectionText = currentSpread
    ? findText(currentSpread, selection?.kind === "text" ? selection.id : null)
    : null;

  const notify = (message: string) => setToast(message);

  const handleBack = async () => {
    const current = latestRef.current;
    if (current) {
      try {
        await saveProject(current.id, current);
      } catch {
        /* autosave error is already surfaced; still allow leaving */
      }
    }
    onBack();
  };

  const handleQuit = async () => {
    if (quitting) return;
    setQuitting(true);
    setQuitError(null);

    // Flush a pending autosave before the server goes away.  A failed save
    // must not silently discard the last edits.
    const current = latestRef.current;
    if (current) {
      const revision = ++saveRevRef.current;
      setSaveStatus("saving");
      try {
        await saveProject(current.id, current);
        if (saveRevRef.current === revision) setSaveStatus("saved");
      } catch (err) {
        setSaveStatus("error");
        setSaveError(err instanceof Error ? err.message : "Speichern fehlgeschlagen.");
        setQuitError(
          "Das Projekt konnte vor dem Beenden nicht gespeichert werden. Die App bleibt geöffnet.",
        );
        setQuitting(false);
        return;
      }
    }

    try {
      await shutdownApp();
      setQuitOverlay(true);
    } catch (err) {
      setQuitError(
        err instanceof Error && err.message
          ? err.message
          : "Fotobuch Studio konnte nicht beendet werden.",
      );
    } finally {
      setQuitting(false);
    }
  };

  /* -------------------------------- Handlers -------------------------------- */

  const handleSelect = (next: Selection) => {
    setSelection(next);
    if (next?.kind === "slot") setTab("image");
    if (next?.kind === "text") setTab("text");
  };

  const handleApplyPageLayout = (side: "left" | "right", layoutId: string) => {
    mutateSpread(
      (spread) =>
        applyPageLayout(
          spread,
          side,
          layoutId,
          layouts.page,
          preset?.trim_mm?.[0] ?? 210,
        ),
      true,
    );
    setSelection(null);
  };

  const handleApplySpreadLayout = (layoutId: "none" | "hero" | "background") => {
    mutateSpread((spread) => applySpreadLayout(spread, layoutId, layouts.spread), true);
    setSelection(null);
  };

  const handleUpdateSlot = (slotId: string, patch: Partial<ImageSlot>, record = false) => {
    mutateSpread(
      (spread) => ({
        ...spread,
        slots: spread.slots.map((slot) => (slot.id === slotId ? { ...slot, ...patch } : slot)),
      }),
      record,
    );
  };

  const handleAssignPhoto = (slotId: string, photoId: string | null) => {
    handleUpdateSlot(slotId, { photo_id: photoId }, true);
  };

  const handleAddFreeSlot = (side: "left" | "right") => {
    if (!currentSpread) return;
    const pageNo = side === "left" ? currentSpread.left_page : currentSpread.right_page;
    if (pageNo === null) {
      notify("Diese Seite ist nicht vorhanden.");
      return;
    }
    const pageW = preset?.trim_mm?.[0] ?? 210;
    const pageH = preset?.trim_mm?.[1] ?? 210;
    const count = countFreeSlots(currentSpread, side, pageW);
    if (count >= MAX_FREE_PER_PAGE) {
      notify(`Maximal ${MAX_FREE_PER_PAGE} freie Bildfelder pro Seite.`);
      return;
    }
    const width = Math.min(95, pageW - 20);
    const height = Math.min(70, pageH - 20);
    const offset = side === "left" ? 0 : pageW;
    const cascadeX = ((count % 3) - 1) * 14;
    const cascadeY = (Math.floor(count / 3) - (count % 3 === 0 ? 0 : 0)) * 14 + (count % 2) * 8;
    const x0 = offset + Math.max(5, Math.min(pageW - width - 5, (pageW - width) / 2 + cascadeX));
    const y0 = Math.max(5, Math.min(pageH - height - 5, (pageH - height) / 2 + cascadeY));
    const slot: ImageSlot = {
      id: uid("sl"),
      rect: [x0, y0, x0 + width, y0 + height],
      photo_id: null,
      zoom: 1,
      focus_x: 0.5,
      focus_y: 0.5,
      role: "free",
      fit: "cover",
    };
    mutateSpread((spread) => ({ ...spread, slots: [...spread.slots, slot] }), true);
    setSelection({ kind: "slot", id: slot.id });
    setTab("image");
    notify("Freies Bildfeld eingefügt – Foto hineinziehen, Rahmen mit den Griffen ziehen.");
  };

  const handleDeleteFreeSlot = (slotId: string) => {
    mutateSpread(
      (spread) => ({ ...spread, slots: spread.slots.filter((slot) => slot.id !== slotId) }),
      true,
    );
    setSelection(null);
  };

  const handleSlotRect = (slotId: string, rect: Rect) => {
    handleUpdateSlot(slotId, { rect }, false);
  };

  const handleDropPhoto = (slotId: string, photoId: string) => {
    if (!photoMap.has(photoId)) return;
    handleUpdateSlot(slotId, { photo_id: photoId }, true);
    notify("Foto zugewiesen.");
  };

  const handleAddText = () => {
    if (!currentSpread) return;
    const centerX = currentSpread.right_page !== null ? 450 : 150;
    const text: TextElement = {
      id: uid("t"),
      rect: [centerX - 100, 135, centerX + 100, 165],
      content: "Neuer Text",
      font: "serif",
      size_pt: 24,
      line_height: 1.3,
      color: "#111111",
      align: "center",
      valign: "top",
      weight: "normal",
      italic: false,
    };
    mutateSpread((spread) => ({ ...spread, texts: [...spread.texts, text] }), true);
    setSelection({ kind: "text", id: text.id });
    setTab("text");
  };

  const handleUpdateText = (textId: string, patch: Partial<TextElement>, record = false) => {
    mutateSpread(
      (spread) => ({
        ...spread,
        texts: spread.texts.map((text) => (text.id === textId ? { ...text, ...patch } : text)),
      }),
      record,
    );
  };

  const handleTextRect = (textId: string, rect: Rect) => {
    handleUpdateText(textId, { rect }, false);
  };

  const handleDeleteText = (textId: string) => {
    mutateSpread(
      (spread) => ({ ...spread, texts: spread.texts.filter((text) => text.id !== textId) }),
      true,
    );
    setSelection(null);
  };

  const handleUpdateCover = (patch: Partial<Cover>, record = true) => {
    commit((current) => ({ ...current, cover: { ...current.cover, ...patch } }), record);
  };

  const handleSpineOverride = (value: number | null) => {
    commit(
      (current) => ({
        ...current,
        spine_override_mm:
          value === null || Number.isNaN(value)
            ? null
            : Math.min(60, Math.max(1, Math.round(value * 100) / 100)),
      }),
      true,
    );
  };

  const handleTitle = (value: string) => {
    commit((current) => ({ ...current, title: value }), false);
  };

  const handleDeleteSelection = () => {
    if (!selection) return;
    if (selection.kind === "text") {
      handleDeleteText(selection.id);
    } else {
      const slot = currentSpread?.slots.find((item) => item.id === selection.id);
      if (slot?.role === "free") handleDeleteFreeSlot(slot.id);
      else if (slot?.photo_id) handleAssignPhoto(slot.id, null);
    }
  };

  /* ------------------------------- Photos ---------------------------------- */

  const handleUpload = async (files: File[]) => {
    setUploading(true);
    let first: PhotoAsset | null = null;
    let failures = 0;
    for (const file of files) {
      try {
        const asset = await uploadPhoto(projectId, file);
        first = first ?? asset;
        setPhotos((current) => [asset, ...current.filter((item) => item.id !== asset.id)]);
      } catch {
        failures += 1;
      }
    }
    setUploading(false);
    if (first) {
      if (selection?.kind === "slot") {
        handleAssignPhoto(selection.id, first.id);
        notify(`„${first.original_name}“ hochgeladen und zugewiesen.`);
      } else {
        notify(`${files.length - failures} Foto(s) hochgeladen.`);
      }
    }
    if (failures) notify(`${failures} Upload(s) fehlgeschlagen.`);
  };

  const handleTrayAssign = (photoId: string) => {
    if (selection?.kind === "slot") {
      handleAssignPhoto(selection.id, photoId);
      notify("Foto zugewiesen.");
    } else {
      notify("Wähle zuerst einen Bildrahmen auf der Doppelseite.");
    }
  };

  /* -------------------------------- Pages ---------------------------------- */

  const runPageOperation = async (
    kind: "add" | "insert" | "delete",
    action: (id: string) => Promise<Project>,
    successMessage: string,
  ) => {
    const before = latestRef.current;
    if (!before || pageBusy) return;
    setPageBusy(kind);
    try {
      let updated = await action(before.id);
      if (!updated || !updated.id || !Array.isArray(updated.spreads) || updated.spreads.length === 0) {
        updated = await getProject(before.id);
      }
      setPast((items) => [...items, clone(before)].slice(-50));
      setFuture([]);
      latestRef.current = updated;
      skipSaveRef.current = true;
      setProject(updated);
      setSaveStatus("saved");
      notify(successMessage);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Seiten konnten nicht geändert werden.");
    } finally {
      setPageBusy(null);
    }
  };

  const handleAddPages = () => {
    void runPageOperation("add", (id) => addPages(id, 4), "4 Seiten hinzugefügt.");
  };

  const handleInsertPages = () => {
    const current = latestRef.current;
    if (!current) return;
    const anchor = current.spreads[spreadIndex];
    if (!anchor) return;
    const isAppend = spreadIndex === current.spreads.length - 1;
    const message = isAppend
      ? "4 Seiten am Ende hinzugefügt."
      : `4 Seiten nach Seite ${spreadLabel(anchor)} eingefügt.`;
    void runPageOperation("insert", (id) => insertPages(id, spreadIndex, 4), message);
  };

  const handleDeletePages = () => {
    const current = latestRef.current;
    if (!current) return;
    const target = current.spreads[spreadIndex];
    if (!target || target.left_page === null || target.right_page === null) return;
    const lastPage = target.left_page + 3;
    const confirmed = window.confirm(
      `Die Doppelseiten mit den Seiten ${target.left_page}–${lastPage} wirklich löschen?\n\n` +
        "Alle Fotos, Texte und Layouts auf diesen Seiten werden entfernt. " +
        "Die Fotos bleiben in der Fotoleiste erhalten.",
    );
    if (!confirmed) return;
    void runPageOperation(
      "delete",
      (id) => deletePages(id, spreadIndex, 4),
      `Seiten ${target.left_page}–${lastPage} gelöscht.`,
    );
  };

  /* ------------------------------- Preflight -------------------------------- */

  const handlePreflight = async () => {
    if (!project || preflightBusy) return;
    setPreflightBusy(true);
    try {
      const report = await runPreflight(project.id);
      setPreflight(report);
    } catch (err) {
      notify(err instanceof Error ? err.message : "Preflight fehlgeschlagen.");
    } finally {
      setPreflightBusy(false);
    }
  };

  const openPreflight = () => {
    setTab("preflight");
    void handlePreflight();
  };

  /* ------------------------------- Keyboard --------------------------------- */

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      const modifier = event.metaKey || event.ctrlKey;
      if (modifier && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redo();
        else undo();
        return;
      }
      if (modifier && event.key.toLowerCase() === "y") {
        event.preventDefault();
        redo();
        return;
      }
      if (event.key === "Delete" || event.key === "Backspace") {
        if (selection) {
          event.preventDefault();
          handleDeleteSelection();
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  /* -------------------------------- Render ---------------------------------- */

  if (quitOverlay) {
    return (
      <div className="quit-overlay" role="status" aria-live="polite">
        <div className="quit-overlay-card">
          <div className="quit-overlay-mark">FS</div>
          <h2>Fotobuch Studio wurde beendet.</h2>
          <p>Du kannst dieses Fenster schließen.</p>
        </div>
      </div>
    );
  }

  if (loading) {
    return (
      <div className="editor-loading">
        <div className="spinner" />
        <p>Projekt wird geladen…</p>
      </div>
    );
  }

  if (loadError || !project) {
    return (
      <div className="editor-error">
        <div className="empty-illustration">⚠️</div>
        <h2>Projekt nicht verfügbar</h2>
        <p className="muted">{loadError ?? "Unbekannter Fehler."}</p>
        <div className="button-row center">
          <button className="btn" onClick={onBack}>
            Zur Projektliste
          </button>
          <button className="btn primary" onClick={() => setReloadToken((v) => v + 1)}>
            Erneut versuchen
          </button>
        </div>
      </div>
    );
  }

  if (!currentSpread) {
    return (
      <div className="editor-error">
        <h2>Keine Doppelseiten vorhanden</h2>
        <button className="btn" onClick={onBack}>
          Zur Projektliste
        </button>
      </div>
    );
  }

  const scale = baseScale * zoom;
  const spreadPages = currentSpread;
  const canInsertPages = project.page_count + 4 <= (preset?.max_pages ?? 202);
  const canDeletePages =
    spreadIndex >= 1 &&
    spreadIndex <= project.spreads.length - 3 &&
    project.page_count - 4 >= (preset?.min_pages ?? 26) &&
    spreadPages.left_page !== null &&
    spreadPages.right_page !== null;

  return (
    <div className="editor">
      <header className="topbar">
        <button className="btn ghost back-btn" onClick={() => void handleBack()}>
          ← Projekte
        </button>
        <div className="title-field">
          <input
            value={project.title}
            onChange={(event) => handleTitle(event.target.value)}
            maxLength={120}
            aria-label="Projekttitel"
          />
          <span className="title-sub">
            {project.page_count} Seiten · {preset?.format_label ?? "21 × 21 cm"}
          </span>
        </div>
        <div className={`save-status ${saveStatus}`} title={saveError ?? ""}>
          <span className="save-dot" />
          {saveStatus === "saving"
            ? "Speichert…"
            : saveStatus === "error"
              ? "Speicherfehler"
              : "Gespeichert"}
        </div>
        <div className="topbar-actions">
          <div className="history-buttons">
            <button
              className="icon-btn"
              onClick={undo}
              disabled={!past.length}
              title="Rückgängig (Strg+Z)"
            >
              ↶
            </button>
            <button
              className="icon-btn"
              onClick={redo}
              disabled={!future.length}
              title="Wiederholen (Strg+Shift+Z)"
            >
              ↷
            </button>
          </div>
          <button className="btn" onClick={openPreflight} disabled={preflightBusy}>
            {preflightBusy ? "Prüft…" : "Preflight"}
          </button>
          <button className="btn primary" onClick={() => setExportOpen(true)}>
            Exportieren
          </button>
          {appInfo?.desktop && (
            <button
              className="btn ghost quit-btn"
              onClick={() => void handleQuit()}
              disabled={quitting}
              title="Fotobuch Studio beenden"
            >
              {quitting ? "Beendet…" : "Beenden"}
            </button>
          )}
        </div>
      </header>

      {quitError && (
        <div className="banner error compact global-banner">
          {quitError}
        </div>
      )}
      {loadWarning && <div className="banner warning compact global-banner">{loadWarning}</div>}
      {saveStatus === "error" && saveError && (
        <div className="banner error compact global-banner">
          {saveError} – Änderungen sind möglicherweise nicht gespeichert.
        </div>
      )}

      <div className="editor-body">
        <aside className="spread-sidebar">
          <div className="sidebar-head">
            <strong>Seiten</strong>
            <span className="muted">{project.spreads.length} Spreads</span>
          </div>
          <div className="spread-list">
            {project.spreads.map((spread, index) => (
              <button
                key={spread.id}
                className={`spread-item${index === spreadIndex ? " active" : ""}`}
                onClick={() => {
                  setSpreadIndex(index);
                  setSelection(null);
                }}
              >
                <span className="spread-thumb-wrap">
                  <img
                    className="spread-thumb"
                    src={previewUrl(project.id, index, 240)}
                    alt=""
                    loading="lazy"
                    onError={(event) => {
                      event.currentTarget.style.visibility = "hidden";
                    }}
                  />
                  <span className="spread-thumb-fallback" />
                </span>
                <span className="spread-label">{spreadLabel(spread)}</span>
                <span className="spread-sub">
                  {spread.slots.filter((slot) => slot.role !== "background").length} Rahmen
                </span>
              </button>
            ))}
          </div>
          <div className="page-actions">
            <span className="page-actions-title">Ausgewählt: {spreadLabel(spreadPages)}</span>
            <button
              className="btn small"
              onClick={handleInsertPages}
              disabled={pageBusy !== null || !canInsertPages}
              title="4 Seiten nach dieser Doppelseite einfügen"
            >
              {pageBusy === "insert" ? "Fügt ein…" : "4 Seiten danach einfügen"}
            </button>
            <button
              className="btn small danger"
              onClick={handleDeletePages}
              disabled={pageBusy !== null || !canDeletePages}
              title="Diese und die folgende Doppelseite löschen (4 Seiten)"
            >
              {pageBusy === "delete" ? "Löscht…" : "4 Seiten löschen"}
            </button>
          </div>
          <button
            className="btn add-pages-btn"
            onClick={handleAddPages}
            disabled={pageBusy !== null || !canInsertPages}
          >
            {pageBusy === "add" ? "Fügt hinzu…" : "+4 Seiten am Ende"}
          </button>
        </aside>

        <main className="canvas-area">
          <div className="canvas-toolbar">
            <div className="canvas-info">
              <strong>Doppelseite {spreadLabel(spreadPages)}</strong>
              <span className="muted">
                {spreadPages.left_page === null
                  ? "Einzelseite rechts"
                  : spreadPages.right_page === null
                    ? "Einzelseite links"
                    : spreadSizeLabel}
              </span>
            </div>
            <div className="zoom-controls">
              <button
                className="icon-btn"
                onClick={() => setZoom((value) => Math.max(0.35, value - 0.1))}
                title="Verkleinern"
              >
                −
              </button>
              <span className="zoom-label">{Math.round(zoom * 100)}%</span>
              <button
                className="icon-btn"
                onClick={() => setZoom((value) => Math.min(3, value + 0.1))}
                title="Vergrößern"
              >
                +
              </button>
              <button className="btn small ghost" onClick={() => setZoom(1)} title="An Fenster anpassen">
                Anpassen
              </button>
            </div>
          </div>
          <div className="canvas-viewport" ref={viewportRef}>
            <SpreadCanvas
              projectId={project.id}
              spread={spreadPages}
              scale={scale}
              photos={photoMap}
              preset={preset}
              selection={selection}
              onSelect={handleSelect}
              onDropPhoto={handleDropPhoto}
              onTextRect={handleTextRect}
              onBeginTextDrag={pushHistory}
              onSlotRect={handleSlotRect}
              onBeginSlotDrag={pushHistory}
            />
          </div>
        </main>

        <Inspector
          tab={tab}
          onTab={setTab}
          project={project}
          spread={spreadPages}
          spreadIndex={spreadIndex}
          preset={preset}
          layouts={layouts}
          photos={photos}
          selectedSlot={selectionSlot}
          selectedText={selectionText}
          onApplyPageLayout={handleApplyPageLayout}
          onApplySpreadLayout={handleApplySpreadLayout}
          onInsertPages={handleInsertPages}
          onDeletePages={handleDeletePages}
          pageBusy={pageBusy}
          canInsertPages={canInsertPages}
          canDeletePages={canDeletePages}
          onUpdateSlot={handleUpdateSlot}
          onAssignPhoto={handleAssignPhoto}
          onAddFreeSlot={handleAddFreeSlot}
          onDeleteFreeSlot={handleDeleteFreeSlot}
          onAddText={handleAddText}
          onUpdateText={handleUpdateText}
          onDeleteText={handleDeleteText}
          onUpdateCover={handleUpdateCover}
          onSpineOverride={handleSpineOverride}
          onRunPreflight={() => void handlePreflight()}
          preflight={preflight}
          preflightBusy={preflightBusy}
          onGoToSpread={(index) => {
            setSpreadIndex(index);
            setSelection(null);
          }}
        />
      </div>

      <PhotoTray
        projectId={project.id}
        photos={photos}
        uploading={uploading}
        selectedSlotId={selectionSlot?.id ?? null}
        onUpload={(files) => void handleUpload(files)}
        onAssign={handleTrayAssign}
      />

      {exportOpen && <ExportModal projectId={project.id} onClose={() => setExportOpen(false)} />}
      {toast && <div className="toast">{toast}</div>}
    </div>
  );
}
