import { describe, expect, it } from "vitest";
import { productImage } from "./product-image";

describe("productImage", () => {
  it("pide a Amazon el tamaño que se pinta y el doble para pantallas densas", () => {
    expect(
      productImage("https://m.media-amazon.com/images/I/71ab+cD-1L._AC_SL1500_.jpg", 160),
    ).toEqual({
      src: "https://m.media-amazon.com/images/I/71ab+cD-1L._SL160_.jpg",
      srcSet:
        "https://m.media-amazon.com/images/I/71ab+cD-1L._SL160_.jpg 1x, https://m.media-amazon.com/images/I/71ab+cD-1L._SL320_.jpg 2x",
    });
  });

  it("también sin modificador previo", () => {
    expect(productImage("https://m.media-amazon.com/images/I/41xyz.png", 64).src).toBe(
      "https://m.media-amazon.com/images/I/41xyz._SL64_.png",
    );
  });

  it("deja tal cual las imágenes que no son de Amazon", () => {
    const url = "https://x.supabase.co/storage/v1/object/public/deal-images/a.jpg";
    expect(productImage(url, 160)).toEqual({ src: url });
    expect(productImage("http://m.media-amazon.com/images/I/41xyz.jpg", 64).srcSet).toBeUndefined();
  });
});
