import { useRef, useState } from "react";
import { thumbnailUrl, uploadPhoto } from "../api";
import type {
  Cover,
  ImageSlot,
  InspectorTab,
  LayoutsResponse,
  PhotoAsset,
  PreflightReport,
  Preset,
  Project,
  Spread,
  TextElement,
} from "../types";
import {
  clamp,
  countFreeSlots,
  coverGeometry,
  effectiveDpi,
  formatDate,
  formatBytes,
  MAX_FREE_PER_PAGE,
  slotSide,
} from "../utils";

interface Props {
  tab: InspectorTab;
  onTab: (tab: InspectorTab) => void;
  project: Project;
  spread: Spread;
  spreadIndex: number;
  preset: Preset | null;
  layouts: LayoutsResponse;
  photos: PhotoAsset[];
  selectedSlot: ImageSlot | null;
  selectedText: TextElement | null;
  onApplyPageLayout: (side: "left" | "right", layoutId: string) => void;
  onApplySpreadLayout: (layoutId: "none" | "hero" | "background") => void;
  onInsertPages: () => void;
  onDeletePages: () => void;
  pageBusy: "add" | "insert" | "delete" | null;
  canInsertPages: boolean;
  canDeletePages: boolean;
  onUpdateSlot: (slotId: string, patch: Partial<ImageSlot>, record?: boolean) => void;
  onAssignPhoto: (slotId: string, photoId: string | null) => void;
  onAddFreeSlot: (side: "left" | "right") => void;
  onDeleteFreeSlot: (slotId: string) => void;
  onAddText: () => void;
  onUpdateText: (textId: string, patch: Partial<TextElement>, record?: boolean) => void;
  onDeleteText: (textId: string) => void;
  onUpdateCover: (patch: Partial<Cover>, record?: boolean) => void;
  onSpineOverride: (value: number | null) => void;
  onRunPreflight: () => void;
  preflight: PreflightReport | null;
  preflightBusy: boolean;
  onGoToSpread: (index: number) => void;
}

const TABS: { id: InspectorTab; label: string }[] = [
  { id: "layout", label: "Layout" },
  { id: "image", label: "Bild" },
  { id: "text", label: "Text" },
  { id: "page", label: "Seite" },
  { id: "cover", label: "Cover" },
  { id: "preflight", label: "Prüfung" },
];

function LayoutMini({
  slots,
  pageW,
  pageH,
}: {
  slots: number[][];
  pageW: number;
  pageH: number;
}) {
  return (
    <span className="layout-mini">
      {slots.map((rect, index) => (
        <span
          key={index}
          style={{
            left: `${(rect[0] / pageW) * 100}%`,
            top: `${(rect[1] / pageH) * 100}%`,
            width: `${((rect[2] - rect[0]) / pageW) * 100}%`,
            height: `${((rect[3] - rect[1]) / pageH) * 100}%`,
          }}
        />
      ))}
    </span>
  );
}

function PhotoThumb({
  projectId,
  photo,
  className,
}: {
  projectId: string;
  photo: PhotoAsset | null;
  className?: string;
}) {
  if (!photo) return <div className={`photo-thumb-empty ${className ?? ""}`}>Kein Foto</div>;
  return (
    <img
      className={`photo-thumb ${className ?? ""}`}
      src={thumbnailUrl(projectId, photo.id)}
      alt={photo.original_name}
    />
  );
}

export default function Inspector(props: Props) {
  const {
    tab,
    onTab,
    project,
    spread,
    spreadIndex,
    preset,
    layouts,
    photos,
    selectedSlot,
    selectedText,
    onApplyPageLayout,
    onApplySpreadLayout,
    onInsertPages,
    onDeletePages,
    pageBusy,
    canInsertPages,
    canDeletePages,
    onUpdateSlot,
    onAssignPhoto,
    onAddFreeSlot,
    onDeleteFreeSlot,
    onAddText,
    onUpdateText,
    onDeleteText,
    onUpdateCover,
    onSpineOverride,
    onRunPreflight,
    preflight,
    preflightBusy,
    onGoToSpread,
  } = props;

  const [target, setTarget] = useState<"auto" | "left" | "right">("auto");
  const [pageLayoutPick, setPageLayoutPick] = useState("single");
  const replaceInputRef = useRef<HTMLInputElement>(null);
  const [replacing, setReplacing] = useState(false);

  const pageW = preset?.trim_mm?.[0] ?? 210;
  const pageH = preset?.trim_mm?.[1] ?? 210;
  const foldX = pageW;

  const autoSide: "left" | "right" = selectedSlot
    ? slotSide(spread, selectedSlot, foldX)
    : selectedText
      ? (selectedText.rect[0] + selectedText.rect[2]) / 2 < foldX
        ? "left"
        : "right"
      : spread.right_page !== null
        ? "right"
        : "left";
  const targetSide: "left" | "right" = target === "auto" ? autoSide : target;
  const sideAvailable = targetSide === "left" ? spread.left_page !== null : spread.right_page !== null;
  const currentPageLayout = spread.page_layouts[targetSide];

  const selectedPhoto = selectedSlot?.photo_id
    ? photos.find((photo) => photo.id === selectedSlot.photo_id) ?? null
    : null;
  const dpi = effectiveDpi(selectedPhoto, selectedSlot);
  const minDpi = preset?.min_dpi ?? 90;
  const recommendedDpi = preset?.recommended_dpi ?? 300;

  const geo = preset && preset.cover ? coverGeometry(preset, project.page_count, project.spine_override_mm) : null;
  const coverPhoto = (id: string | null) => photos.find((photo) => photo.id === id) ?? null;

  const handleReplace = async (file: File | undefined) => {
    if (!file || !selectedSlot) return;
    setReplacing(true);
    try {
      const asset = await uploadPhoto(project.id, file);
      onAssignPhoto(selectedSlot.id, asset.id);
    } catch {
      window.alert("Foto konnte nicht hochgeladen werden. Ist das Backend erreichbar?");
    } finally {
      setReplacing(false);
    }
  };

  const pctLeft = (rect: [number, number, number, number], total: number) => `${(rect[0] / total) * 100}%`;
  const pctTop = (rect: [number, number, number, number], total: number) => `${(rect[1] / total) * 100}%`;
  const pctWidth = (rect: [number, number, number, number], total: number) =>
    `${((rect[2] - rect[0]) / total) * 100}%`;
  const pctHeight = (rect: [number, number, number, number], total: number) =>
    `${((rect[3] - rect[1]) / total) * 100}%`;

  const freeCountTarget = countFreeSlots(spread, targetSide, pageW);

  const setFreeSize = (axis: "w" | "h", value: number) => {
    if (!selectedSlot || selectedSlot.role !== "free") return;
    const side = slotSide(spread, selectedSlot, foldX);
    const pageLeft = side === "left" ? 0 : pageW;
    const [x0, y0, x1, y1] = selectedSlot.rect;
    if (axis === "w") {
      const nx1 = Math.min(pageLeft + pageW, x0 + clamp(value || 10, 10, pageW));
      onUpdateSlot(selectedSlot.id, { rect: [x0, y0, nx1, y1] }, false);
    } else {
      const ny1 = Math.min(pageH, y0 + clamp(value || 10, 10, pageH));
      onUpdateSlot(selectedSlot.id, { rect: [x0, y0, x1, ny1] }, false);
    }
  };

  return (
    <aside className="inspector">
      <nav className="inspector-tabs">
        {TABS.map((item) => (
          <button
            key={item.id}
            className={tab === item.id ? "active" : ""}
            onClick={() => onTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>
      <div className="inspector-body">
        {tab === "layout" && (
          <section className="panel">
            <h3>Seitenlayout</h3>
            <div className="segmented">
              <button
                className={target === "auto" ? "active" : ""}
                onClick={() => setTarget("auto")}
                title="Seite des ausgewählten Elements"
              >
                Auswahl
              </button>
              <button
                className={target === "left" ? "active" : ""}
                onClick={() => setTarget("left")}
                disabled={spread.left_page === null}
              >
                Links
              </button>
              <button
                className={target === "right" ? "active" : ""}
                onClick={() => setTarget("right")}
                disabled={spread.right_page === null}
              >
                Rechts
              </button>
            </div>
            <p className="hint">
              Ziel: {targetSide === "left" ? "linke Seite" : "rechte Seite"}
              {sideAvailable ? "" : " (nicht vorhanden)"}. Fotos der Seite bleiben in Reihenfolge
              erhalten. Die Zwei-Foto-Varianten passen die Rahmen exakt an Quadrat, 4:3 oder
              16:9 an und verteilen sie diagonal; auf der rechten Seite spiegelbildlich.
            </p>
            <div className="layout-grid">
              {layouts.page.map((layout) => (
                <button
                  key={layout.id}
                  className={`layout-card${currentPageLayout === layout.id ? " active" : ""}`}
                  disabled={!sideAvailable}
                  onClick={() => onApplyPageLayout(targetSide, layout.id)}
                >
                  <LayoutMini slots={layout.slots} pageW={pageW} pageH={pageH} />
                  <span>{layout.label}</span>
                </button>
              ))}
            </div>

            <h3 className="spaced">Doppelseite</h3>
            <div className="spread-layout-list">
              {layouts.spread.map((layout) => (
                <button
                  key={layout.id}
                  className={`layout-row${spread.spread_layout === layout.id ? " active" : ""}`}
                  onClick={() => onApplySpreadLayout(layout.id as "none" | "hero" | "background")}
                >
                  <span className="layout-row-icon">
                    {layout.id === "hero" ? "▣" : layout.id === "background" ? "▨" : "▢"}
                  </span>
                  <span>{layout.label}</span>
                </button>
              ))}
            </div>
            <p className="hint">
              „Hero“ ersetzt alle Rahmen durch ein randabfallendes Foto. „Hintergrund“ legt ein
              Foto hinter die bestehenden Rahmen.
            </p>

            <h3 className="spaced">Freie Bildfelder</h3>
            <p className="hint">
              Ein leeres Rechteck, das du frei auf der Seite platzierst (ziehen) und dessen Größe
              du mit den Griffen einstellst. Maximal {MAX_FREE_PER_PAGE} pro Seite. Das Foto
              wird darin als Ausschnitt (cropped) oder komplett sichtbar gezeigt.
            </p>
            <div className="button-row">
              <button
                className="btn small"
                disabled={!sideAvailable || freeCountTarget >= MAX_FREE_PER_PAGE}
                onClick={() => onAddFreeSlot(targetSide)}
              >
                + Freies Bildfeld ({targetSide === "left" ? "links" : "rechts"})
              </button>
            </div>
            <div className="muted small">
              {freeCountTarget}/{MAX_FREE_PER_PAGE} auf der Zielseite
              {freeCountTarget >= MAX_FREE_PER_PAGE ? " – Limit erreicht" : ""}
            </div>
          </section>
        )}

        {tab === "image" && (
          <section className="panel">
            <h3>Bild</h3>
            {!selectedSlot ? (
              <>
                <p className="empty-note">
                  Wähle einen Bildrahmen auf der Doppelseite aus oder ziehe ein Foto aus der Leiste
                  hinein.
                </p>
                <div className="button-row">
                  <button
                    className="btn small"
                    disabled={
                      (autoSide === "left" ? spread.left_page === null : spread.right_page === null) ||
                      countFreeSlots(spread, autoSide, pageW) >= MAX_FREE_PER_PAGE
                    }
                    onClick={() => onAddFreeSlot(autoSide)}
                  >
                    + Freies Bildfeld ({autoSide === "left" ? "links" : "rechts"})
                  </button>
                </div>
                <p className="hint">
                  Oder im Tab „Layout“ ein leeres Rechteck einfügen und frei auf der Seite
                  platzieren.
                </p>
              </>
            ) : (
              <>
                <div className="selected-asset">
                  <PhotoThumb projectId={project.id} photo={selectedPhoto} />
                  <div>
                    <strong>{selectedPhoto?.original_name ?? "Leerer Rahmen"}</strong>
                    <div className="muted small">
                      {selectedPhoto
                        ? `${selectedPhoto.width} × ${selectedPhoto.height} px · ${formatBytes(selectedPhoto.bytes)}`
                        : selectedSlot.role === "background"
                          ? "Hintergrundrahmen"
                          : selectedSlot.role === "free"
                            ? "Freier Rahmen (frei platzierbar)"
                            : "Foto-Rahmen"}
                    </div>
                    <div className="muted small">
                      Rahmen:{" "}
                      {Math.round(selectedSlot.rect[2] - selectedSlot.rect[0])} ×{" "}
                      {Math.round(selectedSlot.rect[3] - selectedSlot.rect[1])} mm
                    </div>
                  </div>
                </div>
                <div className="button-row">
                  <button
                    className="btn small"
                    onClick={() => replaceInputRef.current?.click()}
                    disabled={replacing}
                  >
                    {replacing ? "Lädt…" : "Ersetzen"}
                  </button>
                  <button
                    className="btn small ghost danger"
                    onClick={() => onAssignPhoto(selectedSlot.id, null)}
                    disabled={!selectedSlot.photo_id}
                  >
                    Entfernen
                  </button>
                  {selectedSlot.role === "free" && (
                    <button
                      className="btn small ghost danger"
                      onClick={() => onDeleteFreeSlot(selectedSlot.id)}
                    >
                      Rahmen löschen
                    </button>
                  )}
                  <input
                    ref={replaceInputRef}
                    type="file"
                    accept="image/*"
                    hidden
                    onChange={(event) => {
                      const file = event.target.files?.[0];
                      event.target.value = "";
                      void handleReplace(file);
                    }}
                  />
                </div>

                {selectedSlot.role === "free" && (
                  <>
                    <div className="field">
                      <span>Foto-Anpassung</span>
                      <div className="segmented">
                        <button
                          className={selectedSlot.fit === "cover" ? "active" : ""}
                          onClick={() => onUpdateSlot(selectedSlot.id, { fit: "cover" }, true)}
                          title="Foto füllt den Rahmen, Überstand wird abgeschnitten (Ausschnitt)"
                        >
                          Ausschnitt (cropped)
                        </button>
                        <button
                          className={selectedSlot.fit === "contain" ? "active" : ""}
                          onClick={() => onUpdateSlot(selectedSlot.id, { fit: "contain" }, true)}
                          title="Das ganze Foto ist sichtbar, Rest bleibt frei"
                        >
                          Komplett sichtbar
                        </button>
                      </div>
                    </div>
                    <div className="field-row">
                      <label className="field">
                        <span>Breite (mm)</span>
                        <input
                          type="number"
                          min={10}
                          max={Math.round(pageW)}
                          step={1}
                          value={Math.round(selectedSlot.rect[2] - selectedSlot.rect[0])}
                          onChange={(event) => setFreeSize("w", Number(event.target.value))}
                        />
                      </label>
                      <label className="field">
                        <span>Höhe (mm)</span>
                        <input
                          type="number"
                          min={10}
                          max={Math.round(pageH)}
                          step={1}
                          value={Math.round(selectedSlot.rect[3] - selectedSlot.rect[1])}
                          onChange={(event) => setFreeSize("h", Number(event.target.value))}
                        />
                      </label>
                    </div>
                    <p className="hint">
                      Rahmen auf der Seite ziehen zum Verschieben, Griffe an den Ecken/Kanten zum
                      Skalieren.
                    </p>
                  </>
                )}

                <label className="field range-field">
                  <span>
                    Zoom <b>{selectedSlot.zoom.toFixed(2)}×</b>
                  </span>
                  <input
                    type="range"
                    min={1}
                    max={5}
                    step={0.01}
                    value={clamp(selectedSlot.zoom, 1, 5)}
                    onChange={(event) =>
                      onUpdateSlot(selectedSlot.id, { zoom: Number(event.target.value) }, false)
                    }
                  />
                </label>
                <label className="field range-field">
                  <span>
                    Fokus X <b>{selectedSlot.focus_x.toFixed(2)}</b>
                  </span>
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.01}
                    value={selectedSlot.focus_x}
                    onChange={(event) =>
                      onUpdateSlot(selectedSlot.id, { focus_x: Number(event.target.value) }, false)
                    }
                  />
                </label>
                <label className="field range-field">
                  <span>
                    Fokus Y <b>{selectedSlot.focus_y.toFixed(2)}</b>
                  </span>
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step={0.01}
                    value={selectedSlot.focus_y}
                    onChange={(event) =>
                      onUpdateSlot(selectedSlot.id, { focus_y: Number(event.target.value) }, false)
                    }
                  />
                </label>

                {dpi !== null && (
                  <div
                    className={`dpi-hint ${dpi < minDpi ? "error" : dpi < recommendedDpi ? "warning" : "ok"}`}
                  >
                    <strong>{dpi} dpi</strong> effektiv
                    <span className="muted">
                      {" "}
                      · empfohlen {recommendedDpi}, Minimum {minDpi}
                    </span>
                    {dpi < minDpi && <div>Auflösung zu niedrig für den Druck.</div>}
                    {dpi >= minDpi && dpi < recommendedDpi && (
                      <div>Für großen Druck besser ein höher aufgelöstes Foto verwenden.</div>
                    )}
                  </div>
                )}
                <p className="hint">
                  Tipp: Ziehe ein Foto aus der Leiste direkt auf einen Rahmen, um es zuzuweisen.
                </p>
              </>
            )}
          </section>
        )}

        {tab === "text" && (
          <section className="panel">
            <div className="panel-title-row">
              <h3>Text</h3>
              <button className="btn small" onClick={onAddText}>
                + Text
              </button>
            </div>
            {!selectedText ? (
              <p className="empty-note">
                Kein Text ausgewählt. „+ Text“ fügt einen Text in der Seitenmitte ein; auf der
                Doppelseite kannst du ihn frei verschieben.
              </p>
            ) : (
              <>
                <label className="field">
                  <span>Inhalt</span>
                  <textarea
                    rows={4}
                    value={selectedText.content}
                    onChange={(event) =>
                      onUpdateText(selectedText.id, { content: event.target.value }, false)
                    }
                  />
                </label>
                <div className="field-row">
                  <label className="field">
                    <span>Schrift</span>
                    <select
                      value={selectedText.font}
                      onChange={(event) =>
                        onUpdateText(
                          selectedText.id,
                          { font: event.target.value as TextElement["font"] },
                          true,
                        )
                      }
                    >
                      <option value="serif">Serif</option>
                      <option value="sans">Sans</option>
                    </select>
                  </label>
                  <label className="field">
                    <span>Größe (pt)</span>
                    <input
                      type="number"
                      min={4}
                      max={200}
                      step={1}
                      value={selectedText.size_pt}
                      onChange={(event) =>
                        onUpdateText(
                          selectedText.id,
                          { size_pt: clamp(Number(event.target.value) || 4, 4, 200) },
                          false,
                        )
                      }
                    />
                  </label>
                </div>
                <div className="field-row">
                  <label className="field">
                    <span>Zeilenabstand</span>
                    <input
                      type="number"
                      min={0.8}
                      max={3}
                      step={0.05}
                      value={selectedText.line_height}
                      onChange={(event) =>
                        onUpdateText(
                          selectedText.id,
                          { line_height: clamp(Number(event.target.value) || 1, 0.8, 3) },
                          false,
                        )
                      }
                    />
                  </label>
                  <label className="field">
                    <span>Farbe</span>
                    <div className="color-field">
                      <input
                        type="color"
                        value={selectedText.color}
                        onChange={(event) =>
                          onUpdateText(selectedText.id, { color: event.target.value }, true)
                        }
                      />
                      <code>{selectedText.color}</code>
                    </div>
                  </label>
                </div>
                <div className="field">
                  <span>Ausrichtung</span>
                  <div className="segmented">
                    {(["left", "center", "right"] as const).map((align) => (
                      <button
                        key={align}
                        className={selectedText.align === align ? "active" : ""}
                        onClick={() => onUpdateText(selectedText.id, { align }, true)}
                      >
                        {align === "left" ? "Links" : align === "center" ? "Mitte" : "Rechts"}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="field">
                  <span>Vertikal</span>
                  <div className="segmented">
                    {(["top", "middle", "bottom"] as const).map((valign) => (
                      <button
                        key={valign}
                        className={selectedText.valign === valign ? "active" : ""}
                        onClick={() => onUpdateText(selectedText.id, { valign }, true)}
                      >
                        {valign === "top" ? "Oben" : valign === "middle" ? "Mitte" : "Unten"}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="button-row">
                  <button
                    className={`btn small${selectedText.weight === "bold" ? " active-toggle" : ""}`}
                    onClick={() =>
                      onUpdateText(
                        selectedText.id,
                        { weight: selectedText.weight === "bold" ? "normal" : "bold" },
                        true,
                      )
                    }
                  >
                    <b>B</b> Fett
                  </button>
                  <button
                    className={`btn small${selectedText.italic ? " active-toggle" : ""}`}
                    onClick={() =>
                      onUpdateText(selectedText.id, { italic: !selectedText.italic }, true)
                    }
                  >
                    <i>I</i> Kursiv
                  </button>
                  <button
                    className="btn small ghost danger"
                    onClick={() => onDeleteText(selectedText.id)}
                  >
                    Löschen
                  </button>
                </div>
                <div className="muted small">
                  Position: x {Math.round(selectedText.rect[0])} mm, y{" "}
                  {Math.round(selectedText.rect[1])} mm · auf der Seite ziehen zum Verschieben.
                </div>
              </>
            )}
          </section>
        )}

        {tab === "page" && (
          <section className="panel">
            <h3>Seite</h3>
            <div className="info-grid">
              <span>Spread</span>
              <strong>{spreadIndex + 1}</strong>
              <span>Linke Seite</span>
              <strong>{spread.left_page ?? "–"}</strong>
              <span>Rechte Seite</span>
              <strong>{spread.right_page ?? "–"}</strong>
              <span>Seitenlayouts</span>
              <strong>
                {spread.page_layouts.left} / {spread.page_layouts.right}
              </strong>
              <span>Spread-Layout</span>
              <strong>{spread.spread_layout}</strong>
            </div>
            <label className="field">
              <span>Layout</span>
              <select
                value={pageLayoutPick}
                onChange={(event) => setPageLayoutPick(event.target.value)}
              >
                {layouts.page.map((layout) => (
                  <option key={layout.id} value={layout.id}>
                    {layout.label}
                  </option>
                ))}
              </select>
            </label>
            <div className="button-row">
              <button
                className="btn small"
                disabled={spread.left_page === null}
                onClick={() => onApplyPageLayout("left", pageLayoutPick)}
              >
                Auf links anwenden
              </button>
              <button
                className="btn small"
                disabled={spread.right_page === null}
                onClick={() => onApplyPageLayout("right", pageLayoutPick)}
              >
                Auf rechts anwenden
              </button>
            </div>
            <div className="page-manage">
              <h4>Seiten verwalten</h4>
              <p className="hint">
                Seiten können nur in 4er-Blöcken geändert werden, damit die CEWE-Seitenzahl
                gültig bleibt. Eingefügt wird nach der aktuellen Doppelseite; gelöscht werden
                die aktuelle und die folgende Doppelseite. Die erste und die letzte Seite
                bleiben immer erhalten.
              </p>
              <div className="button-row">
                <button
                  className="btn small"
                  onClick={onInsertPages}
                  disabled={pageBusy !== null || !canInsertPages}
                >
                  {pageBusy === "insert" ? "Fügt ein…" : "4 Seiten danach einfügen"}
                </button>
                <button
                  className="btn small danger"
                  onClick={onDeletePages}
                  disabled={pageBusy !== null || !canDeletePages}
                >
                  {pageBusy === "delete" ? "Löscht…" : "4 Seiten löschen"}
                </button>
              </div>
            </div>
            <p className="hint">
              Seitenhintergründe sind im MVP über das Spread-Layout „Foto als Hintergrund“ umgesetzt.
            </p>
          </section>
        )}

        {tab === "cover" && (
          <section className="panel">
            <h3>Cover</h3>
            {!preset && <p className="empty-note">Preset nicht geladen – Cover-Vorschau nicht verfügbar.</p>}
            {geo && preset && (
              <>
                <div
                  className="cover-preview"
                  style={{ aspectRatio: `${geo.width_mm} / ${geo.height_mm}` }}
                >
                  <div
                    className="cover-zone cover-back"
                    style={{
                      left: pctLeft(geo.back, geo.width_mm),
                      top: pctTop(geo.back, geo.height_mm),
                      width: pctWidth(geo.back, geo.width_mm),
                      height: pctHeight(geo.back, geo.height_mm),
                    }}
                  >
                    {project.cover.background_photo_id && (
                      <img
                        className="cover-zone-img"
                        src={thumbnailUrl(project.id, project.cover.background_photo_id)}
                        alt=""
                      />
                    )}
                    {project.cover.back_photo_id && (
                      <img
                        className="cover-zone-img"
                        src={thumbnailUrl(project.id, project.cover.back_photo_id)}
                        alt=""
                      />
                    )}
                    <span className="cover-zone-label">Rückseite</span>
                  </div>
                  {geo.barcode && (
                    <span
                      className="barcode-zone"
                      style={{
                        left: pctLeft(geo.barcode, geo.width_mm),
                        top: pctTop(geo.barcode, geo.height_mm),
                        width: pctWidth(geo.barcode, geo.width_mm),
                        height: pctHeight(geo.barcode, geo.height_mm),
                      }}
                    >
                      Barcode
                    </span>
                  )}
                  <div
                    className="cover-zone cover-spine"
                    style={{
                      left: pctLeft(geo.spine, geo.width_mm),
                      top: pctTop(geo.spine, geo.height_mm),
                      width: pctWidth(geo.spine, geo.width_mm),
                      height: pctHeight(geo.spine, geo.height_mm),
                    }}
                  >
                    {project.cover.spine_photo_id && (
                      <img
                        className="cover-zone-img"
                        src={thumbnailUrl(project.id, project.cover.spine_photo_id)}
                        alt=""
                      />
                    )}
                    {project.cover.spine_text && (
                      <span className="spine-text" style={{ color: project.cover.text_color }}>
                        {project.cover.spine_text}
                      </span>
                    )}
                    <span className="cover-zone-label">Rücken</span>
                  </div>
                  <div
                    className="cover-zone cover-front"
                    style={{
                      left: pctLeft(geo.front, geo.width_mm),
                      top: pctTop(geo.front, geo.height_mm),
                      width: pctWidth(geo.front, geo.width_mm),
                      height: pctHeight(geo.front, geo.height_mm),
                    }}
                  >
                    {project.cover.background_photo_id && (
                      <img
                        className="cover-zone-img"
                        src={thumbnailUrl(project.id, project.cover.background_photo_id)}
                        alt=""
                      />
                    )}
                    {project.cover.front_photo_id && (
                      <img
                        className="cover-zone-img"
                        src={thumbnailUrl(project.id, project.cover.front_photo_id)}
                        alt=""
                      />
                    )}
                    <span className="cover-title" style={{ color: project.cover.title_color }}>
                      {project.cover.title}
                    </span>
                    <span className="cover-subtitle" style={{ color: project.cover.text_color }}>
                      {project.cover.subtitle}
                    </span>
                    <span className="cover-zone-label">Vorderseite</span>
                  </div>
                </div>
                <div className="cover-meta">
                  <span>
                    {geo.width_mm.toFixed(1)} × {geo.height_mm.toFixed(1)} mm
                  </span>
                  <span>Rücken {geo.spine_mm.toFixed(1)} mm</span>
                </div>
                {!preset.cover.spine.verified && project.spine_override_mm === null && (
                  <div className="banner warning compact">
                    Rückenbreite ist eine Schätzung. Bitte mit dem CEWE-Vorlagen-Generator
                    abgleichen und ggf. überschreiben.
                  </div>
                )}
              </>
            )}

            <label className="field">
              <span>Titel vorne</span>
              <input
                value={project.cover.title}
                maxLength={120}
                onChange={(event) => onUpdateCover({ title: event.target.value }, false)}
              />
            </label>
            <label className="field">
              <span>Untertitel</span>
              <input
                value={project.cover.subtitle}
                maxLength={160}
                onChange={(event) => onUpdateCover({ subtitle: event.target.value }, false)}
              />
            </label>
            <label className="field">
              <span>Rücken-Text</span>
              <input
                value={project.cover.spine_text}
                maxLength={120}
                onChange={(event) => onUpdateCover({ spine_text: event.target.value }, false)}
              />
            </label>
            {(["front_photo_id", "back_photo_id", "spine_photo_id", "background_photo_id"] as const).map(
              (key) => {
                const labels: Record<typeof key, string> = {
                  front_photo_id: "Vorderseite",
                  back_photo_id: "Rückseite",
                  spine_photo_id: "Rücken",
                  background_photo_id: "Hintergrund",
                };
                return (
                  <label className="field" key={key}>
                    <span>{labels[key]}</span>
                    <select
                      value={project.cover[key] ?? ""}
                      onChange={(event) =>
                        onUpdateCover({ [key]: event.target.value || null } as Partial<Cover>, true)
                      }
                    >
                      <option value="">– kein Foto –</option>
                      {photos.map((photo) => (
                        <option key={photo.id} value={photo.id}>
                          {photo.original_name}
                        </option>
                      ))}
                    </select>
                  </label>
                );
              },
            )}
            <div className="field-row">
              <label className="field">
                <span>Titelfarbe</span>
                <div className="color-field">
                  <input
                    type="color"
                    value={project.cover.title_color}
                    onChange={(event) => onUpdateCover({ title_color: event.target.value }, false)}
                  />
                  <code>{project.cover.title_color}</code>
                </div>
              </label>
              <label className="field">
                <span>Textfarbe</span>
                <div className="color-field">
                  <input
                    type="color"
                    value={project.cover.text_color}
                    onChange={(event) => onUpdateCover({ text_color: event.target.value }, false)}
                  />
                  <code>{project.cover.text_color}</code>
                </div>
              </label>
            </div>
            <label className="field">
              <span>Rückenbreite (Override, mm)</span>
              <input
                type="number"
                min={1}
                max={60}
                step={0.1}
                value={project.spine_override_mm ?? ""}
                placeholder={geo ? `automatisch: ${geo.spine_mm.toFixed(1)}` : ""}
                onChange={(event) => {
                  if (event.target.value === "") onSpineOverride(null);
                  else onSpineOverride(Number(event.target.value));
                }}
              />
            </label>
          </section>
        )}

        {tab === "preflight" && (
          <section className="panel">
            <div className="panel-title-row">
              <h3>Preflight</h3>
              <button className="btn small primary" onClick={onRunPreflight} disabled={preflightBusy}>
                {preflightBusy ? "Prüft…" : preflight ? "Erneut prüfen" : "Prüfen"}
              </button>
            </div>
            {!preflight && !preflightBusy && (
              <p className="empty-note">
                Prüft Seitenzahl, fehlende Fotos, effektive Auflösung, Textpositionen und
                Rückenbreite.
              </p>
            )}
            {preflight && (
              <>
                <div className={`preflight-summary ${preflight.ok ? "ok" : "error"}`}>
                  {preflight.ok ? "Export bereit" : "Fehler gefunden"}
                  <span>
                    {preflight.errors.length} Fehler · {preflight.warnings.length} Warnungen ·{" "}
                    {preflight.infos.length} Hinweise
                  </span>
                </div>
                {(["error", "warning", "info"] as const).map((severity) => {
                  const issues = preflight[severity === "error" ? "errors" : severity === "warning" ? "warnings" : "infos"];
                  return issues.length ? (
                    <div key={severity} className="issue-group">
                      <h4 className={`issue-heading ${severity}`}>
                        {severity === "error" ? "Fehler" : severity === "warning" ? "Warnungen" : "Hinweise"}
                      </h4>
                      {issues.map((issue, index) => (
                        <div key={`${issue.code}-${index}`} className={`issue ${severity}`}>
                          <span className="issue-icon">
                            {severity === "error" ? "!" : severity === "warning" ? "△" : "i"}
                          </span>
                          <div>
                            <div>{issue.message}</div>
                            <div className="issue-meta">
                              <code>{issue.code}</code>
                              {issue.spread_index !== null && issue.spread_index !== undefined && (
                                <button
                                  className="link-btn"
                                  onClick={() => onGoToSpread(issue.spread_index as number)}
                                >
                                  Zu Spread {issue.spread_index + 1}
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : null;
                })}
                {Object.keys(preflight.stats ?? {}).length > 0 && (
                  <div className="stats">
                    {Object.entries(preflight.stats).map(([key, value]) => (
                      <div key={key}>
                        <span>{key}</span>
                        <strong>{String(value)}</strong>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
            <p className="hint">Stand: {formatDate(project.updated_at)}</p>
          </section>
        )}
      </div>
    </aside>
  );
}
