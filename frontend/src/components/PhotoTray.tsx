import { useRef, useState } from "react";
import { thumbnailUrl } from "../api";
import type { PhotoAsset } from "../types";
import { formatBytes } from "../utils";

interface Props {
  projectId: string;
  photos: PhotoAsset[];
  uploading: boolean;
  selectedSlotId: string | null;
  onUpload: (files: File[]) => void;
  onAssign: (photoId: string) => void;
}

export default function PhotoTray({
  projectId,
  photos,
  uploading,
  selectedSlotId,
  onUpload,
  onAssign,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [draggingId, setDraggingId] = useState<string | null>(null);
  const [fileHover, setFileHover] = useState(false);

  return (
    <section
      className={`photo-tray${fileHover ? " file-hover" : ""}`}
      onDragOver={(event) => {
        if (event.dataTransfer.types.includes("Files")) {
          event.preventDefault();
          setFileHover(true);
        }
      }}
      onDragLeave={() => setFileHover(false)}
      onDrop={(event) => {
        if (event.dataTransfer.files.length) {
          event.preventDefault();
          setFileHover(false);
          onUpload(Array.from(event.dataTransfer.files));
        }
      }}
    >
      <div className="tray-head">
        <div className="tray-title">
          <strong>Fotos</strong>
          <span className="muted">{photos.length}</span>
        </div>
        <div className="tray-hint">
          {selectedSlotId
            ? "Klick weist das Foto dem ausgewählten Rahmen zu."
            : "Foto auf einen Rahmen ziehen oder Rahmen auswählen."}
        </div>
        <button
          className="btn small"
          onClick={() => inputRef.current?.click()}
          disabled={uploading}
        >
          {uploading ? "Lädt hoch…" : "+ Fotos hochladen"}
        </button>
        <input
          ref={inputRef}
          type="file"
          accept="image/jpeg,image/png,image/webp,image/tiff"
          multiple
          hidden
          onChange={(event) => {
            const files = Array.from(event.target.files ?? []);
            if (files.length) onUpload(files);
            event.target.value = "";
          }}
        />
      </div>
      <div className="tray-scroll">
        {photos.length === 0 && !uploading && (
          <div className="tray-empty">
            Noch keine Fotos – lade JPEG/PNG hoch oder ziehe Dateien hierher.
          </div>
        )}
        {uploading && (
          <div className="tray-tile uploading-tile">
            <div className="spinner small" />
            <span>Upload…</span>
          </div>
        )}
        {photos.map((photo) => (
          <button
            key={photo.id}
            className={`tray-tile${draggingId === photo.id ? " dragging" : ""}`}
            draggable
            onDragStart={(event) => {
              event.dataTransfer.setData("application/x-fotobuch-photo", photo.id);
              event.dataTransfer.setData("text/plain", photo.id);
              event.dataTransfer.effectAllowed = "copy";
              setDraggingId(photo.id);
            }}
            onDragEnd={() => setDraggingId(null)}
            onClick={() => onAssign(photo.id)}
            title={`${photo.original_name} · ${photo.width} × ${photo.height} px · ${formatBytes(photo.bytes)}`}
          >
            <img
              src={thumbnailUrl(projectId, photo.id)}
              alt={photo.original_name}
              loading="lazy"
              draggable={false}
            />
            <span className="tray-name">{photo.original_name}</span>
            <span className="tray-dims">
              {photo.width} × {photo.height}
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}
