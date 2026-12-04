import { useEffect, useRef, useState, type PointerEvent } from "react";
import { Crop, Loader2, RotateCcw, X } from "lucide-react";

import type { CropArea } from "../image-crop";
import { dragCropFrame, FULL_CROP, isFullCrop, type CropHandle } from "../crop-frame";

interface Point {
  x: number;
  y: number;
}

interface TelegramImageCropperProps {
  imageUrl: string;
  saving: boolean;
  onAccept: (crop: CropArea) => void;
  onCancel: () => void;
}

interface DragState {
  handle: CropHandle;
  start: Point;
  startCrop: CropArea;
}

const HANDLES: ReadonlyArray<{ handle: CropHandle; className: string; cursor: string }> = [
  { handle: "nw", className: "-left-3 -top-3 size-7", cursor: "cursor-nwse-resize" },
  { handle: "ne", className: "-right-3 -top-3 size-7", cursor: "cursor-nesw-resize" },
  { handle: "sw", className: "-bottom-3 -left-3 size-7", cursor: "cursor-nesw-resize" },
  { handle: "se", className: "-bottom-3 -right-3 size-7", cursor: "cursor-nwse-resize" },
  {
    handle: "n",
    className: "-top-3 left-1/2 h-7 w-12 -translate-x-1/2",
    cursor: "cursor-ns-resize",
  },
  {
    handle: "s",
    className: "-bottom-3 left-1/2 h-7 w-12 -translate-x-1/2",
    cursor: "cursor-ns-resize",
  },
  {
    handle: "w",
    className: "-left-3 top-1/2 h-12 w-7 -translate-y-1/2",
    cursor: "cursor-ew-resize",
  },
  {
    handle: "e",
    className: "-right-3 top-1/2 h-12 w-7 -translate-y-1/2",
    cursor: "cursor-ew-resize",
  },
];

/** Forma visible de cada tirador: escuadras en las esquinas y barras en los lados. */
function HandleMark({ handle }: { handle: CropHandle }) {
  const base = "pointer-events-none absolute bg-cyan-glow shadow-[0_0_0_1px_rgba(0,0,0,0.6)]";
  if (handle.length === 2) {
    const v = handle.includes("n") ? "top-3" : "bottom-3";
    const h = handle.includes("w") ? "left-3" : "right-3";
    return (
      <>
        <span className={`${base} ${v} ${h} h-1 w-5`} />
        <span className={`${base} ${v} ${h} h-5 w-1`} />
      </>
    );
  }
  if (handle === "n" || handle === "s") {
    return (
      <span className={`${base} left-1/2 top-1/2 h-1 w-8 -translate-x-1/2 -translate-y-1/2`} />
    );
  }
  return <span className={`${base} left-1/2 top-1/2 h-8 w-1 -translate-x-1/2 -translate-y-1/2`} />;
}

export function TelegramImageCropper({
  imageUrl,
  saving,
  onAccept,
  onCancel,
}: TelegramImageCropperProps) {
  const selectionLayerRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<DragState | null>(null);
  // Como en el editor de fotos del móvil: el marco empieza en la imagen entera.
  const [crop, setCrop] = useState<CropArea>(FULL_CROP);
  const [dragging, setDragging] = useState(false);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !saving) onCancel();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onCancel, saving]);

  const pointFromEvent = (event: PointerEvent<HTMLDivElement>): Point => {
    const rect = selectionLayerRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0 || rect.height === 0) return { x: 0, y: 0 };
    return {
      x: (event.clientX - rect.left) / rect.width,
      y: (event.clientY - rect.top) / rect.height,
    };
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (saving) return;
    const target = event.target as HTMLElement;
    const handle = target.closest<HTMLElement>("[data-crop-handle]")?.dataset.cropHandle as
      | CropHandle
      | undefined;
    if (!handle) return;
    dragRef.current = { handle, start: pointFromEvent(event), startCrop: crop };
    setDragging(true);
    event.preventDefault();
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const point = pointFromEvent(event);
    setCrop(
      dragCropFrame(drag.startCrop, drag.handle, point.x - drag.start.x, point.y - drag.start.y),
    );
  };

  const finishDrag = () => {
    dragRef.current = null;
    setDragging(false);
  };

  const untouched = isFullCrop(crop);

  return (
    <div
      className="fixed inset-0 z-[70] flex items-center justify-center bg-black/85 p-3 backdrop-blur-sm sm:p-6"
      onPointerDown={(event) => {
        if (event.target === event.currentTarget && !saving) onCancel();
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="telegram-crop-title"
        className="flex max-h-[calc(100vh-1.5rem)] w-full max-w-4xl flex-col border border-surface-700 bg-surface-800 shadow-2xl sm:max-h-[calc(100vh-3rem)]"
      >
        <header className="flex shrink-0 items-center justify-between border-b border-surface-700 px-4 py-3 sm:px-5">
          <div className="flex items-center gap-2">
            <Crop className="size-4 text-cyan-glow" />
            <h2
              id="telegram-crop-title"
              className="font-mono text-xs font-bold uppercase text-cyan-glow sm:text-sm"
            >
              Recortar imagen
            </h2>
          </div>
          <button
            type="button"
            aria-label="Cancelar recorte"
            onClick={onCancel}
            disabled={saving}
            className="p-2 text-muted-foreground transition-colors hover:text-alert-red focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-cyan-glow disabled:opacity-40"
          >
            <X className="size-4" />
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-auto bg-surface-900 p-3 sm:p-5">
          <p className="mb-3 text-center font-mono text-[10px] uppercase text-muted-foreground sm:text-xs">
            Arrastra los lados o las esquinas del marco hacia dentro. Arrastra desde dentro para
            moverlo
          </p>
          <div className="flex min-h-56 items-center justify-center overflow-hidden p-4">
            <div className="relative inline-flex max-w-full">
              <img
                src={imageUrl}
                alt="Imagen que se va a recortar"
                draggable={false}
                className="block max-h-[58vh] max-w-full select-none object-contain"
              />
              <div
                ref={selectionLayerRef}
                data-testid="crop-selection-layer"
                className="absolute inset-0 touch-none select-none"
                onPointerDown={handlePointerDown}
                onPointerMove={handlePointerMove}
                onPointerUp={finishDrag}
                onPointerCancel={finishDrag}
              >
                <div
                  data-testid="crop-frame"
                  data-crop-handle="move"
                  className="absolute cursor-move border-2 border-cyan-glow shadow-[0_0_0_9999px_rgba(0,0,0,0.62)]"
                  style={{
                    left: `${crop.x * 100}%`,
                    top: `${crop.y * 100}%`,
                    width: `${crop.width * 100}%`,
                    height: `${crop.height * 100}%`,
                  }}
                >
                  {dragging && (
                    <div className="pointer-events-none absolute inset-0">
                      {["33.333%", "66.666%"].map((at) => (
                        <span key={`v${at}`}>
                          <span
                            className="absolute inset-y-0 w-px bg-white/30"
                            style={{ left: at }}
                          />
                          <span
                            className="absolute inset-x-0 h-px bg-white/30"
                            style={{ top: at }}
                          />
                        </span>
                      ))}
                    </div>
                  )}
                  {HANDLES.map(({ handle, className, cursor }) => (
                    <span
                      key={handle}
                      data-crop-handle={handle}
                      data-testid={`crop-handle-${handle}`}
                      aria-hidden="true"
                      className={`absolute z-10 ${className} ${cursor}`}
                    >
                      <HandleMark handle={handle} />
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>

        <footer className="flex shrink-0 flex-col gap-2 border-t border-surface-700 p-3 sm:flex-row sm:items-center sm:justify-between sm:px-5 sm:py-4">
          <button
            type="button"
            onClick={() => setCrop(FULL_CROP)}
            disabled={saving || untouched}
            className="flex min-h-10 items-center justify-center gap-2 border border-surface-700 px-4 font-mono text-xs uppercase text-muted-foreground transition-colors hover:border-cyan-glow hover:text-cyan-glow focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-cyan-glow disabled:opacity-40"
          >
            <RotateCcw className="size-3.5" />
            Restablecer
          </button>
          <div className="grid grid-cols-2 gap-2 sm:flex">
            <button
              type="button"
              onClick={onCancel}
              disabled={saving}
              className="min-h-10 border border-surface-700 px-5 font-mono text-xs font-bold uppercase transition-colors hover:border-alert-red hover:text-alert-red focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-cyan-glow disabled:opacity-40"
            >
              Cancelar
            </button>
            <button
              type="button"
              onClick={() => onAccept(crop)}
              disabled={untouched || saving}
              className="flex min-h-10 items-center justify-center gap-2 bg-cyan-glow px-5 font-mono text-xs font-bold uppercase text-surface-900 transition-colors hover:bg-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-glow focus-visible:ring-offset-2 focus-visible:ring-offset-surface-800 disabled:opacity-50"
            >
              {saving && <Loader2 className="size-4 animate-spin" />}
              {saving ? "Guardando..." : "Aceptar recorte"}
            </button>
          </div>
        </footer>
      </section>
    </div>
  );
}
