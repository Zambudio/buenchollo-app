import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";

import { compressImage } from "./compress-image";

const drawImage = vi.fn();
const fillRect = vi.fn();
const close = vi.fn();
let produced: { type: string; size: number };
let toBlob: MockInstance<HTMLCanvasElement["toBlob"]>;

function bigFile(type = "image/png", name = "foto.grande.png") {
  return new File([new Uint8Array(1000)], name, { type });
}

describe("compressImage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    produced = { type: "image/webp", size: 100 };
    vi.stubGlobal(
      "createImageBitmap",
      vi.fn().mockResolvedValue({ width: 3200, height: 1600, close }),
    );
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
      drawImage,
      fillRect,
    } as unknown as CanvasRenderingContext2D & null);
    toBlob = vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((callback) => {
      callback(new Blob([new Uint8Array(produced.size)], { type: produced.type }));
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("reduce y convierte a WebP con la extensión correcta", async () => {
    const out = await compressImage(bigFile(), { maxSide: 1600 });
    expect(out.type).toBe("image/webp");
    expect(out.name).toBe("foto.grande.webp");
    const canvas = toBlob.mock.contexts[0] as HTMLCanvasElement;
    expect([canvas.width, canvas.height]).toEqual([1600, 800]);
    expect(fillRect).not.toHaveBeenCalled(); // conserva la transparencia
    expect(close).toHaveBeenCalled();
  });

  it("en JPEG aplana sobre blanco", async () => {
    produced.type = "image/jpeg";
    const out = await compressImage(bigFile(), { maxSide: 1600, type: "image/jpeg" });
    expect(out.name).toBe("foto.grande.jpg");
    expect(fillRect).toHaveBeenCalled();
  });

  it("devuelve el original si el navegador no genera ese formato o no se gana nada", async () => {
    const file = bigFile();
    produced.type = "image/png"; // Safari
    expect(await compressImage(file, { maxSide: 1600 })).toBe(file);
    produced = { type: "image/webp", size: 2000 };
    expect(await compressImage(file, { maxSide: 1600 })).toBe(file);
  });

  it("no toca GIF ni AVIF, y un fallo al leer la imagen no impide subirla", async () => {
    const gif = bigFile("image/gif", "a.gif");
    expect(await compressImage(gif, { maxSide: 1600 })).toBe(gif);
    expect(createImageBitmap).not.toHaveBeenCalled();
    vi.stubGlobal("createImageBitmap", vi.fn().mockRejectedValue(new Error("ilegible")));
    const broken = bigFile();
    expect(await compressImage(broken, { maxSide: 1600 })).toBe(broken);
  });
});
