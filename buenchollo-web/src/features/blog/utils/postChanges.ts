import type { JSONContent } from "@tiptap/core";
import type { BlogPostFormInput } from "@/features/blog/schemas/blogPostSchema";
import type { BlogPostCreatePayload, BlogPostUpdatePayload } from "@/services/api/blog";

export type PostForm = BlogPostFormInput & { tags: string[] };

const IMAGE_FIELDS = ["cover_image_url", "cover_image_alt", "og_image_url"] as const;

export function toPayload(form: PostForm, content: JSONContent): BlogPostCreatePayload {
  return {
    title: form.title,
    excerpt: form.excerpt || null,
    content,
    cover_image_url: form.cover_image_url || null,
    cover_image_alt: form.cover_image_alt || null,
    category_id: form.category_id || null,
    tags: form.tags,
    seo_title: form.seo_title || null,
    seo_description: form.seo_description || null,
    canonical_url: form.canonical_url || null,
    og_image_url: form.og_image_url || null,
    is_featured: !!form.is_featured,
  };
}

/** Solo lo que se ha editado desde que se abrió el artículo: lo que haya cambiado
 *  mientras tanto por otro lado (p. ej. la portada) se respeta. Si se edita alguna de
 *  sus imágenes, lleva las que había al abrirlo para que la API detecte el conflicto. */
export function changedFields(
  saved: BlogPostCreatePayload,
  current: BlogPostCreatePayload,
): BlogPostUpdatePayload {
  const keys = Object.keys(current) as (keyof BlogPostCreatePayload)[];
  const changes: BlogPostUpdatePayload = Object.fromEntries(
    keys
      .filter((key) => JSON.stringify(current[key]) !== JSON.stringify(saved[key]))
      .map((key) => [key, current[key]]),
  );
  if (IMAGE_FIELDS.some((key) => key in changes)) {
    changes.seen_images = {
      cover_image_url: saved.cover_image_url ?? null,
      cover_image_alt: saved.cover_image_alt ?? null,
      og_image_url: saved.og_image_url ?? null,
    };
  }
  return changes;
}
