/** Los listados enseñan también las fichas sin oferta, detrás de las vigentes.
 *  Al pedir un descuento mínimo no: sin oferta no hay descuento. */
export function includesNoOffer(params: { disc?: number }): boolean {
  return params.disc == null;
}
