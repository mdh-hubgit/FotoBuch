import { useRef, useState } from "react";
import { photoFileUrl } from "../api";
import type { PhotoAsset, Preset, Rect, Selection, Spread, TextElement } from "../types";
import { BLEED, FOLD_X, PAGE_W, SPREAD_H, SPREAD_W, slotSide } from "../utils";

interface Props {
  projectId: string;
  spread: Spread;
  scale: number;
  photos: Map<string, PhotoAsset>;
  preset: Preset | null;
  selection: Selection;
  onSelect: (selection: Selection) => void;
  onDropPhoto: (slotId: string, photoId: string) => void;
  onTextRect: (textId: string, rect: Rect) => void;
  onBeginTextDrag: () => void;
}

const PT_TO_MM = 25.4 / 72;

export default function SpreadCanvas({
  projectId,
  spread,
  scale,
  photos,
  preset,
  selection,
  onSelect,
  onDropPhoto,
  onTextRect,
  onBeginTextDrag,
}: Props) {
  const [dragOverSlot, setDragOverSlot] = useState<string | null>(null);
  const [draggingText, setDraggingText] = useState<string | null>(null);
  const dragRef = useRef<{
    id: string;
    startX: number;
    startY: number;
    rect: Rect;
    started: boolean;
  } | null>(null);

  const sx = (mm: number) => (mm + BLEED) * scale;
  const sy = (mm: number) => (mm + BLEED) * scale;

  const box = (rect: Rect): React.CSSProperties => ({
    left: sx(rect[0]),
    top: sy(rect[1]),
    width: (rect[2] - rect[0]) * scale,
    height: (rect[3] - rect[1]) * scale,
  });

  const safe = preset?.safe_mm ?? 5;
  const gutter = preset?.gutter_mm ?? 10;
  const ordered = [...spread.slots].sort((a, b) => {
    if (a.role === b.role) return 0;
    return a.role === "background" ? -1 : 1;
  });

  const handleTextPointerDown = (event: React.PointerEvent<HTMLDivElement>, text: TextElement) => {
    if (event.button !== 0) return;
    event.stopPropagation();
    event.preventDefault();
    onSelect({ kind: "text", id: text.id });
    dragRef.current = {
      id: text.id,
      startX: event.clientX,
      startY: event.clientY,
      rect: [...text.rect] as Rect,
      started: false,
    };
    setDraggingText(text.id);
    try {
      event.currentTarget.setPointerCapture(event.pointerId);
    } catch {
      /* ignore */
    }
  };

  const handleTextPointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const dx = (event.clientX - drag.startX) / scale;
    const dy = (event.clientY - drag.startY) / scale;
    if (!drag.started) {
      if (Math.abs(dx) < 0.4 && Math.abs(dy) < 0.4) return;
      drag.started = true;
      onBeginTextDrag();
    }
    const [x0, y0, x1, y1] = drag.rect;
    const width = x1 - x0;
    const height = y1 - y0;
    const nx = Math.max(0, Math.min(SPREAD_W - width, x0 + dx));
    const ny = Math.max(0, Math.min(SPREAD_H - height, y0 + dy));
    onTextRect(drag.id, [nx, ny, nx + width, ny + height]);
  };

  const handleTextPointerUp = (event: React.PointerEvent<HTMLDivElement>) => {
    dragRef.current = null;
    setDraggingText(null);
    try {
      event.currentTarget.releasePointerCapture(event.pointerId);
    } catch {
      /* ignore */
    }
  };

  return (
    <div
      className="spread-canvas"
      style={{ width: (SPREAD_W + 2 * BLEED) * scale, height: (SPREAD_H + 2 * BLEED) * scale }}
      onPointerDown={() => onSelect(null)}
    >
      {/* bleed area */}
      <div className="bleed-area" style={{ left: 0, top: 0, right: 0, bottom: 0 }} />
      {/* trim */}
      <div
        className="trim-area"
        style={{
          left: sx(0),
          top: sy(0),
          width: SPREAD_W * scale,
          height: SPREAD_H * scale,
        }}
      />
      {/* safe area */}
      <div
        className="safe-area"
        style={{
          left: sx(safe),
          top: sy(safe),
          width: (SPREAD_W - 2 * safe) * scale,
          height: (SPREAD_H - 2 * safe) * scale,
        }}
      />
      {/* gutter tint */}
      <div
        className="gutter-area"
        style={{
          left: sx(FOLD_X - gutter / 2),
          top: sy(0),
          width: gutter * scale,
          height: SPREAD_H * scale,
        }}
      />
      {/* fold */}
      <div
        className="fold-line"
        style={{ left: sx(FOLD_X), top: sy(-BLEED + 1), height: (SPREAD_H + 2 * BLEED - 2) * scale }}
      >
        <span>Falz</span>
      </div>

      {ordered.map((slot) => {
        const photo = slot.photo_id ? photos.get(slot.photo_id) : null;
        const selected = selection?.kind === "slot" && selection.id === slot.id;
        const isDragOver = dragOverSlot === slot.id;
        return (
          <div
            key={slot.id}
            className={[
              "slot",
              slot.role === "background" ? "slot-background" : "",
              selected ? "selected" : "",
              isDragOver ? "drag-over" : "",
              photo ? "has-photo" : "empty",
            ]
              .filter(Boolean)
              .join(" ")}
            style={box(slot.rect)}
            onPointerDown={(event) => {
              event.stopPropagation();
              onSelect({ kind: "slot", id: slot.id });
            }}
            onDragOver={(event) => {
              event.preventDefault();
              event.stopPropagation();
              event.dataTransfer.dropEffect = "copy";
              if (dragOverSlot !== slot.id) setDragOverSlot(slot.id);
            }}
            onDragLeave={(event) => {
              event.stopPropagation();
              if (dragOverSlot === slot.id) setDragOverSlot(null);
            }}
            onDrop={(event) => {
              event.preventDefault();
              event.stopPropagation();
              setDragOverSlot(null);
              const photoId =
                event.dataTransfer.getData("application/x-fotobuch-photo") ||
                event.dataTransfer.getData("text/plain");
              if (photoId) onDropPhoto(slot.id, photoId);
            }}
          >
            {photo ? (
              <img
                className="slot-img"
                src={photoFileUrl(projectId, photo.id)}
                alt={photo.original_name}
                draggable={false}
                style={{
                  objectFit: "cover",
                  objectPosition: `${slot.focus_x * 100}% ${slot.focus_y * 100}%`,
                  transform: `scale(${slot.zoom})`,
                  transformOrigin: `${slot.focus_x * 100}% ${slot.focus_y * 100}%`,
                }}
              />
            ) : (
              <div className="slot-placeholder">
                <span className="slot-icon">{slot.role === "background" ? "▧" : "＋"}</span>
                <span>{slot.role === "background" ? "Hintergrund" : "Foto ablegen"}</span>
              </div>
            )}
            {selected && photo && (
              <span className="slot-badge">
                {slotSide(spread, slot) === "left" ? "L" : "R"} · {slot.zoom.toFixed(1)}×
              </span>
            )}
          </div>
        );
      })}

      {spread.texts.map((text) => {
        const selected = selection?.kind === "text" && selection.id === text.id;
        const fontFamily =
          text.font === "serif"
            ? 'Georgia, "Times New Roman", serif'
            : 'Arial, "Helvetica Neue", sans-serif';
        return (
          <div
            key={text.id}
            className={`text-element${selected ? " selected" : ""}${draggingText === text.id ? " dragging" : ""}`}
            style={{ ...box(text.rect), cursor: "move" }}
            onPointerDown={(event) => handleTextPointerDown(event, text)}
            onPointerMove={handleTextPointerMove}
            onPointerUp={handleTextPointerUp}
            onPointerCancel={handleTextPointerUp}
            onDoubleClick={(event) => {
              event.stopPropagation();
              onSelect({ kind: "text", id: text.id });
            }}
            title="Ziehen zum Verschieben · Inhalt rechts bearbeiten"
          >
            <div
              className="text-inner"
              style={{
                justifyContent:
                  text.valign === "top" ? "flex-start" : text.valign === "bottom" ? "flex-end" : "center",
              }}
            >
              <span
                style={{
                  fontFamily,
                  fontSize: text.size_pt * PT_TO_MM * scale,
                  lineHeight: text.line_height,
                  color: text.color,
                  textAlign: text.align,
                  fontWeight: text.weight === "bold" ? 700 : 400,
                  fontStyle: text.italic ? "italic" : "normal",
                }}
              >
                {text.content || " "}
              </span>
            </div>
          </div>
        );
      })}

      {/* page numbers */}
      {spread.left_page !== null && (
        <div
          className="page-number-indicator"
          style={{ left: sx(PAGE_W / 2), top: sy(SPREAD_H - 7) }}
        >
          Seite {spread.left_page}
        </div>
      )}
      {spread.right_page !== null && (
        <div
          className="page-number-indicator"
          style={{ left: sx(PAGE_W + PAGE_W / 2), top: sy(SPREAD_H - 7) }}
        >
          Seite {spread.right_page}
        </div>
      )}
    </div>
  );
}
