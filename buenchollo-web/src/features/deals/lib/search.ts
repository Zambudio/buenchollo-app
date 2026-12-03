/** Al buscar por texto (sin descuento mínimo) también salen las fichas «Sin
 *  oferta»: siguen publicadas y deben poder encontrarse. */
export function includesNoOffer(params: { q?: string; disc?: number }): boolean {
  return !!params.q?.trim() && params.disc == null;
}
