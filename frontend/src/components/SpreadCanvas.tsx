import { useRef, useState } from "react";
import { photoFileUrl } from "../api";
import type { ImageSlot, PhotoAsset, Preset, Rect, Selection, Spread, TextElement } from "../types";
import { DEFAULT_BLEED, DEFAULT_PAGE_H, DEFAULT_PAGE_W, slotSide } from "../utils";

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
  onSlotRect: (slotId: string, rect: Rect) => void;
  onBeginSlotDrag: () => void;
}

const PT_TO_MM = 25.4 / 72;
const MIN_FREE_MM = 10;

type HandleId = "nw" | "n" | "ne" | "e" | "se" | "s" | "sw" | "w";

const FREE_HANDLES: { id: HandleId; x: number; y: number; cursor: string }[] = [
  { id: "nw", x: 0, y: 0, cursor: "nwse-resize" },
  { id: "n", x: 0.5, y: 0, cursor: "ns-resize" },
  { id: "ne", x: 1, y: 0, cursor: "nesw-resize" },
  { id: "e", x: 1, y: 0.5, cursor: "ew-resize" },
  { id: "se", x: 1, y: 1, cursor: "nwse-resize" },
  { id: "s", x: 0.5, y: 1, cursor: "ns-resize" },
  { id: "sw", x: 0, y: 1, cursor: "nesw-resize" },
  { id: "w", x: 0, y: 0.5, cursor: "ew-resize" },
];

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
  onSlotRect,
  onBeginSlotDrag,
}: Props) {
  const [dragOverSlot, setDragOverSlot] = useState<string | null>(null);
  const [draggingText, setDraggingText] = useState<string | null>(null);
  const [draggingSlot, setDraggingSlot] = useState<string | null>(null);
  const dragRef = useRef<{
    id: string;
    startX: number;
    startY: number;
    rect: Rect;
    started: boolean;
  } | null>(null);
  const slotDragRef = useRef<{
    id: string;
    startX: number;
    startY: number;
    rect: Rect;
    started: boolean;
    mode: "move" | "resize";
    handle: HandleId | null;
    pageLeft: number;
  } | null>(null);

  const pageW = preset?.trim_mm?.[0] ?? DEFAULT_PAGE_W;
  const pageH = preset?.trim_mm?.[1] ?? DEFAULT_PAGE_H;
  const bleed = preset?.bleed_mm ?? DEFAULT_BLEED;
  const spreadW = pageW * 2;
  const spreadH = pageH;
  const foldX = pageW;

  const sx = (mm: number) => (mm + bleed) * scale;
  const sy = (mm: number) => (mm + bleed) * scale;

  const box = (rect: Rect): React.CSSProperties => ({
    left: sx(rect[0]),
    top: sy(rect[1]),
    width: (rect[2] - rect[0]) * scale,
    height: (rect[3] - rect[1]) * scale,
  });

  const safe = preset?.safe_mm ?? 5;
  const gutter = preset?.gutter_mm ?? 10;
  const ordered = [...spread.slots].sort((a, b) => {
    const rank = (role: string) => (role === "background" ? 0 : role === "free" ? 2 : 1);
    return rank(a.role) - rank(b.role);
  });

  /* ------------------------- free-frame drag / resize ------------------------ */

  const beginSlotDrag = (
    event: React.PointerEvent,
    slot: ImageSlot,
    mode: "move" | "resize",
    handle: HandleId | null,
  ) => {
    const side = slotSide(spread, slot, foldX);
    slotDragRef.current = {
      id: slot.id,
      startX: event.clientX,
      startY: event.clientY,
      rect: [...slot.rect] as Rect,
      started: false,
      mode,
      handle,
      pageLeft: side === "left" ? 0 : pageW,
    };
    setDraggingSlot(slot.id);
    try {
      (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
    } catch {
      /* ignore */
    }
  };

  const handleFreePointerDown = (event: React.PointerEvent<HTMLDivElement>, slot: ImageSlot) => {
    if (event.button !== 0) return;
    event.stopPropagation();
    onSelect({ kind: "slot", id: slot.id });
    beginSlotDrag(event, slot, "move", null);
  };

  const handleResizePointerDown = (
    event: React.PointerEvent<HTMLSpanElement>,
    slot: ImageSlot,
    handle: HandleId,
  ) => {
    if (event.button !== 0) return;
    event.stopPropagation();
    onSelect({ kind: "slot", id: slot.id });
    beginSlotDrag(event, slot, "resize", handle);
  };

  const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

  const handleSlotPointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = slotDragRef.current;
    if (!drag) return;
    const dx = (event.clientX - drag.startX) / scale;
    const dy = (event.clientY - drag.startY) / scale;
    if (!drag.started) {
      if (Math.abs(dx) < 0.4 && Math.abs(dy) < 0.4) return;
      drag.started = true;
      onBeginSlotDrag();
    }
    const [sx0, sy0, sx1, sy1] = drag.rect;
    const pageRight = drag.pageLeft + pageW;
    if (drag.mode === "move") {
      const width = sx1 - sx0;
      const height = sy1 - sy0;
      const nx = clamp(sx0 + dx, drag.pageLeft, pageRight - width);
      const ny = clamp(sy0 + dy, 0, pageH - height);
      onSlotRect(drag.id, [nx, ny, nx + width, ny + height]);
      return;
    }
    const handle = drag.handle ?? "se";
    let x0 = sx0;
    let y0 = sy0;
    let x1 = sx1;
    let y1 = sy1;
    if (handle.includes("w")) x0 = clamp(sx0 + dx, drag.pageLeft, sx1 - MIN_FREE_MM);
    if (handle.includes("e")) x1 = clamp(sx1 + dx, sx0 + MIN_FREE_MM, pageRight);
    if (handle.includes("n")) y0 = clamp(sy0 + dy, 0, sy1 - MIN_FREE_MM);
    if (handle.includes("s")) y1 = clamp(sy1 + dy, sy0 + MIN_FREE_MM, pageH);
    onSlotRect(drag.id, [x0, y0, x1, y1]);
  };

  const handleSlotPointerUp = (event: React.PointerEvent<HTMLDivElement>) => {
    slotDragRef.current = null;
    setDraggingSlot(null);
    try {
      event.currentTarget.releasePointerCapture(event.pointerId);
    } catch {
      /* ignore */
    }
  };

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
    const nx = Math.max(0, Math.min(spreadW - width, x0 + dx));
    const ny = Math.max(0, Math.min(spreadH - height, y0 + dy));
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
      style={{ width: (spreadW + 2 * bleed) * scale, height: (spreadH + 2 * bleed) * scale }}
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
          width: spreadW * scale,
          height: spreadH * scale,
        }}
      />
      {/* safe area */}
      <div
        className="safe-area"
        style={{
          left: sx(safe),
          top: sy(safe),
          width: (spreadW - 2 * safe) * scale,
          height: (spreadH - 2 * safe) * scale,
        }}
      />
      {/* gutter tint */}
      <div
        className="gutter-area"
        style={{
          left: sx(foldX - gutter / 2),
          top: sy(0),
          width: gutter * scale,
          height: spreadH * scale,
        }}
      />
      {/* fold */}
      <div
        className="fold-line"
        style={{ left: sx(foldX), top: sy(-bleed + 1), height: (spreadH + 2 * bleed - 2) * scale }}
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
              slot.role === "free" ? "slot-free" : "",
              slot.role === "free" && slot.fit === "contain" && photo ? "slot-fit-contain" : "",
              selected ? "selected" : "",
              isDragOver ? "drag-over" : "",
              draggingSlot === slot.id ? "dragging" : "",
              photo ? "has-photo" : "empty",
            ]
              .filter(Boolean)
              .join(" ")}
            style={{ ...box(slot.rect), cursor: slot.role === "free" ? "move" : undefined }}
            onPointerDown={(event) => {
              if (slot.role === "free") {
                handleFreePointerDown(event, slot);
              } else {
                event.stopPropagation();
                onSelect({ kind: "slot", id: slot.id });
              }
            }}
            onPointerMove={slot.role === "free" ? handleSlotPointerMove : undefined}
            onPointerUp={slot.role === "free" ? handleSlotPointerUp : undefined}
            onPointerCancel={slot.role === "free" ? handleSlotPointerUp : undefined}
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
                  objectFit: slot.fit === "contain" ? "contain" : "cover",
                  objectPosition: `${slot.focus_x * 100}% ${slot.focus_y * 100}%`,
                  transform: `scale(${slot.zoom})`,
                  transformOrigin: `${slot.focus_x * 100}% ${slot.focus_y * 100}%`,
                }}
              />
            ) : (
              <div className="slot-placeholder">
                <span className="slot-icon">{slot.role === "background" ? "▧" : "＋"}</span>
                <span>
                  {slot.role === "background"
                    ? "Hintergrund"
                    : slot.role === "free"
                      ? "Foto ablegen · frei platzierbar"
                      : "Foto ablegen"}
                </span>
              </div>
            )}
            {selected && slot.role === "free" &&
              FREE_HANDLES.map((handle) => (
                <span
                  key={handle.id}
                  className="slot-handle"
                  style={{
                    left: `${handle.x * 100}%`,
                    top: `${handle.y * 100}%`,
                    cursor: handle.cursor,
                  }}
                  onPointerDown={(event) => handleResizePointerDown(event, slot, handle.id)}
                  title="Größe ändern"
                />
              ))}
            {selected && photo && (
              <span className="slot-badge">
                {slotSide(spread, slot, foldX) === "left" ? "L" : "R"} · {slot.zoom.toFixed(1)}×
                {slot.role === "free"
                  ? ` · ${Math.round(slot.rect[2] - slot.rect[0])}×${Math.round(slot.rect[3] - slot.rect[1])} mm`
                  : ""}
              </span>
            )}
            {selected && !photo && slot.role === "free" && (
              <span className="slot-badge">
                {Math.round(slot.rect[2] - slot.rect[0])}×{Math.round(slot.rect[3] - slot.rect[1])} mm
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
          style={{ left: sx(pageW / 2), top: sy(spreadH - 7) }}
        >
          Seite {spread.left_page}
        </div>
      )}
      {spread.right_page !== null && (
        <div
          className="page-number-indicator"
          style={{ left: sx(pageW + pageW / 2), top: sy(spreadH - 7) }}
        >
          Seite {spread.right_page}
        </div>
      )}
    </div>
  );
}
