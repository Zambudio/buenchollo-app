import type { CropArea } from "./image-crop";

/** Tirador del marco de recorte: lados (n, s, e, w), esquinas o el interior. */
export type CropHandle = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw" | "move";

export const FULL_CROP: CropArea = { x: 0, y: 0, width: 1, height: 1 };

/** Lado mínimo del marco (fracción de la imagen). */
export const MIN_CROP_SIZE = 0.05;

const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));

export function isFullCrop(crop: CropArea): boolean {
  return crop.x <= 0 && crop.y <= 0 && crop.width >= 1 && crop.height >= 1;
}

/** Marco resultante de arrastrar `handle` (dx, dy) desde `start`, en
 *  coordenadas normalizadas 0-1. Proporción libre: cada lado se mueve solo;
 *  el marco nunca sale de la imagen ni baja de `MIN_CROP_SIZE`. */
export function dragCropFrame(
  start: CropArea,
  handle: CropHandle,
  dx: number,
  dy: number,
): CropArea {
  if (handle === "move") {
    return {
      ...start,
      x: clamp(start.x + dx, 0, 1 - start.width),
      y: clamp(start.y + dy, 0, 1 - start.height),
    };
  }

  let left = start.x;
  let top = start.y;
  let right = start.x + start.width;
  let bottom = start.y + start.height;
  if (handle.includes("w")) left = clamp(left + dx, 0, right - MIN_CROP_SIZE);
  if (handle.includes("e")) right = clamp(right + dx, left + MIN_CROP_SIZE, 1);
  if (handle.includes("n")) top = clamp(top + dy, 0, bottom - MIN_CROP_SIZE);
  if (handle.includes("s")) bottom = clamp(bottom + dy, top + MIN_CROP_SIZE, 1);
  return { x: left, y: top, width: right - left, height: bottom - top };
}
