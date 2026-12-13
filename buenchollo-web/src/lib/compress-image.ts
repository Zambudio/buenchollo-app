/**
 * Reduce una imagen en el navegador antes de subirla a Storage. Cada visita (y
 * cada bot) descarga el fichero tal cual y gasta la cuota de transferencia de
 * Supabase: un PNG de 1,9 MB se queda en ~100 KB en WebP (ADR-028).
 *
 * Si el navegador no puede convertirla, o no se gana nada, devuelve el original.
 */

/** Los nombres de fichero son únicos: lo subido nunca cambia y se puede cachear un año. */
export const IMMUTABLE_CACHE_SECONDS = "31536000";

const QUALITY = 0.82;
/** Un GIF puede ser animado y el AVIF ya pesa menos que el resultado. */
const SKIPPED_TYPES = ["image/gif", "image/avif", "image/svg+xml"];

interface CompressOptions {
  maxSide: number;
  /** JPEG donde el destino no admite WebP (Telegram, Instagram): aplana sobre blanco. */
  type?: "image/webp" | "image/jpeg";
}

const EXTENSIONS = { "image/webp": "webp", "image/jpeg": "jpg" } as const;

export async function compressImage(
  file: File,
  { maxSide, type = "image/webp" }: CompressOptions,
): Promise<File> {
  if (SKIPPED_TYPES.includes(file.type) || typeof createImageBitmap !== "function") return file;
  let bitmap: ImageBitmap | null = null;
  try {
    bitmap = await createImageBitmap(file);
    const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const context = canvas.getContext("2d");
    if (!context) return file;
    if (type === "image/jpeg") {
      context.fillStyle = "#ffffff";
      context.fillRect(0, 0, canvas.width, canvas.height);
    }
    context.imageSmoothingQuality = "high";
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, type, QUALITY));
    // Safari ignora "image/webp" y devuelve un PNG: se comprueba el tipo real.
    if (!blob || blob.type !== type || blob.size >= file.size) return file;
    const baseName = file.name.replace(/\.[^.]+$/, "") || "imagen";
    return new File([blob], `${baseName}.${EXTENSIONS[type]}`, { type });
  } catch {
    return file;
  } finally {
    bitmap?.close();
  }
}
