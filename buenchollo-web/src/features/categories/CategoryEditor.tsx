/**
 * Edición de una categoría desde el panel: intro SEO y portada. La portada se
 * fija a mano (URL o imagen subida a Storage, excepción aprobada ADR-002) y
 * gana al refresco automático hasta que se vuelve a «automática».
 */
import { useState } from "react";
import { toast } from "sonner";
import { errorMessage } from "@/lib/errors";
import { categoriesService, type Category } from "@/services/api/categories";

const MAX_INTRO = 600;
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;

const SOURCE_LABEL: Record<string, string> = {
  deal: "automática (chollo)",
  amazon: "automática (Amazon)",
  manual: "manual",
};

export function CategoryEditor({
  category,
  userId,
  onSaved,
}: {
  category: Category;
  userId: string | undefined;
  onSaved: () => void;
}) {
  const [intro, setIntro] = useState(category.description ?? "");
  const [coverUrl, setCoverUrl] = useState("");
  const [busy, setBusy] = useState(false);

  const save = async (payload: Parameters<typeof categoriesService.update>[1], done: string) => {
    setBusy(true);
    try {
      await categoriesService.update(category.id, payload);
      toast.success(done);
      setCoverUrl("");
      onSaved();
    } catch (error: unknown) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const upload = async (file: File | undefined) => {
    if (!file || !userId) return;
    if (!file.type.startsWith("image/")) return void toast.error("No es una imagen");
    if (file.size > MAX_IMAGE_BYTES) return void toast.error("Máximo 5 MB");
    setBusy(true);
    const { supabase } = await import("@/integrations/supabase/client");
    const ext = file.name.split(".").pop();
    const path = `${userId}/category-${category.slug}-${Date.now().toString(36)}.${ext}`;
    const { error } = await supabase.storage.from("deal-images").upload(path, file);
    setBusy(false);
    if (error) return void toast.error(error.message);
    const { publicUrl } = supabase.storage.from("deal-images").getPublicUrl(path).data;
    await save({ cover_image_url: publicUrl }, "Portada subida");
  };

  return (
    <div className="mt-3 grid gap-3 border-t border-surface-700 pt-3 sm:grid-cols-[120px_minmax(0,1fr)]">
      <div className="grid gap-1 content-start">
        <span className="size-[120px] rounded-lg bg-white grid place-items-center overflow-hidden">
          {category.cover_image_url ? (
            <img
              src={category.cover_image_url}
              alt={`Portada de ${category.name}`}
              width={120}
              height={120}
              className="size-full object-contain p-2"
            />
          ) : (
            <span className="text-xs text-slate-500">Sin portada</span>
          )}
        </span>
        <span className="font-mono text-[0.68rem] text-muted-foreground">
          {SOURCE_LABEL[category.cover_source ?? ""] ?? "sin portada"}
        </span>
      </div>
      <div className="grid gap-2 min-w-0">
        <label className="grid gap-1 text-xs font-mono text-muted-foreground">
          Intro (H1 «Chollos de {category.name}» y meta description)
          <textarea
            value={intro}
            maxLength={MAX_INTRO}
            rows={3}
            onChange={(event) => setIntro(event.target.value)}
            className="bg-surface-900 border border-surface-700 px-3 py-2 text-sm text-foreground outline-none focus:border-cyan-glow"
          />
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => void save({ description: intro }, "Intro guardada")}
            className="bg-cyan-glow text-surface-900 font-mono text-xs font-bold px-3 py-2"
          >
            Guardar intro
          </button>
          <span className="font-mono text-[0.68rem] text-muted-foreground">
            {intro.length}/{MAX_INTRO}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="url"
            placeholder="https://… (portada manual)"
            value={coverUrl}
            onChange={(event) => setCoverUrl(event.target.value)}
            className="flex-1 min-w-48 bg-surface-900 border border-surface-700 px-3 py-2 font-mono text-sm outline-none focus:border-cyan-glow"
          />
          <button
            type="button"
            disabled={busy || !coverUrl.startsWith("https://")}
            onClick={() => void save({ cover_image_url: coverUrl.trim() }, "Portada fijada")}
            className="border border-surface-600 font-mono text-xs px-3 py-2 disabled:opacity-50"
          >
            Usar URL
          </button>
          <label className="border border-surface-600 font-mono text-xs px-3 py-2 cursor-pointer">
            Subir imagen
            <input
              type="file"
              accept="image/*"
              className="sr-only"
              disabled={busy}
              onChange={(event) => void upload(event.target.files?.[0])}
            />
          </label>
          {category.cover_source === "manual" && (
            <button
              type="button"
              disabled={busy}
              onClick={() => void save({ cover_mode: "auto" }, "Portada automática")}
              className="border border-surface-600 font-mono text-xs px-3 py-2"
            >
              Volver a automática
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
