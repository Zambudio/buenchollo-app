import { z } from "zod";

/** Parámetro de texto de la URL. TanStack los lee como JSON (`?q=4070` llega como
 *  número): se pasa a texto, y lo que no sea un valor suelto se ignora. */
export const textParam = z
  .union([z.string(), z.number().transform(String), z.boolean().transform(String)])
  .optional()
  .catch(undefined);
