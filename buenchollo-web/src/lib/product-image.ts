/**
 * Tamaño justo para las fotos de producto. Las de la CDN de Amazon admiten el
 * modificador `._SL{px}_` en el nombre: se pide la anchura que se pinta (1x)
 * y el doble para pantallas densas (2x). El resto de URLs se dejan tal cual.
 */
const AMAZON_IMAGE =
  /^(https:\/\/(?:m\.media-amazon\.com|images-(?:eu|na)\.ssl-images-amazon\.com)\/images\/I\/[^/.]+)(?:\.[^/]*?)?\.(jpe?g|png|webp)$/i;

export interface ProductImageSource {
  src: string;
  srcSet?: string;
}

export function productImage(url: string, width: number): ProductImageSource {
  const match = AMAZON_IMAGE.exec(url);
  if (!match) return { src: url };
  const [, base, ext] = match;
  const sized = (px: number) => `${base}._SL${px}_.${ext}`;
  return { src: sized(width), srcSet: `${sized(width)} 1x, ${sized(width * 2)} 2x` };
}
