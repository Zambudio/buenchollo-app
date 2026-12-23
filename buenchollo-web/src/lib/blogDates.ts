interface PostDates {
  published_at?: string | null;
  updated_at?: string | null;
}

/** Fecha de la última edición, o `null` si el artículo no ha cambiado desde que se publicó. */
export function editedAt({ published_at, updated_at }: PostDates): string | null {
  if (!published_at || !updated_at) return null;
  return Date.parse(updated_at) > Date.parse(published_at) ? updated_at : null;
}

/** Última modificación para buscadores y sitemap: la misma fecha que ve el lector. */
export function lastModifiedAt(post: PostDates): string | null {
  return editedAt(post) ?? post.published_at ?? post.updated_at ?? null;
}
