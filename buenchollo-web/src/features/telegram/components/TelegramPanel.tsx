/**
 * Panel lateral de publicación en Telegram.
 * Se abre desde el formulario de admin cuando el usuario quiere previsualizar
 * y editar el post antes de publicar.
 */

import { useEffect, useRef, useState } from "react";
import {
  CalendarClock,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Crop,
  RotateCw,
  Loader2,
  Plus,
  Send,
  Share2,
  Trash2,
  X,
} from "lucide-react";
import { captionProblem, channelLabel, defaultChannelId } from "../channels";
import { whatsappNotice } from "../whatsapp-notice";
import { toast } from "sonner";
import {
  isAlreadyPublished,
  telegramApi,
  type TelegramChannel,
  type TelegramGenerateRequest,
  type TelegramPublication,
} from "@/services/api/telegram";
import { formatPrice, toDatetimeLocal } from "@/lib/format";
import {
  cropAndUploadTelegramImage,
  rotateAndUploadTelegramImage,
  type CropArea,
} from "../image-crop";
import { copyWhatsAppText, shareToWhatsApp } from "../whatsapp-share";
import { TelegramImageCropper } from "./TelegramImageCropper";

/** Límite de imágenes que acepta la API al guardar un chollo programado. */
export const MAX_TELEGRAM_IMAGES = 20;

export interface TelegramScheduleRequest {
  text: string;
  image_url: string | null;
  /** Lista final de imágenes tras eliminar/editar en el panel. */
  images: string[];
  scheduled_at: string;
  telegram_channel_id: string;
}

interface TelegramPanelProps {
  /** Datos del deal con los que generar el post */
  dealData: TelegramGenerateRequest & {
    images?: string[];
    image_url?: string | null;
    /** Chollo ya guardado: se registra la publicación y se ofrece la última enviada. */
    deal_id?: string | null;
    /** Tienda, para la tarjeta de oferta (imagen). Sin ella, la API usa la del chollo guardado. */
    store_name?: string | null;
    /** Borrador ya preparado (Editar chollo): se carga tal cual, sin regenerar. */
    initial_text?: string | null;
    /** El precio anterior es el PVP recomendado (chollos automáticos). */
    recommended?: boolean;
  };
  onClose: () => void;
  onSchedule?: (request: TelegramScheduleRequest) => Promise<boolean>;
  defaultScheduledAt?: string | null;
}

function defaultScheduleDate(): string {
  const next = new Date();
  next.setSeconds(0, 0);
  next.setMinutes(next.getMinutes() + 10);
  if (next.getMinutes() !== 0) {
    next.setHours(next.getHours() + 1, 0, 0, 0);
  }
  return toDatetimeLocal(next.toISOString());
}

function extractLocalSuggestions(title: string, desc: string, allCats: string[]): string[] {
  if (!allCats.length) return [];
  const text = `${title} ${desc}`.toLowerCase();
  const found: string[] = [];
  for (const cat of allCats) {
    const raw = cat.replace(/^#/, "").toLowerCase();
    if (raw.length >= 4 && text.includes(raw)) {
      found.push(cat);
      if (found.length >= 2) break;
    }
  }
  return found;
}

export function TelegramPanel({
  dealData,
  onClose,
  onSchedule,
  defaultScheduledAt,
}: TelegramPanelProps) {
  const [text, setText] = useState("");
  const [generating, setGenerating] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const publicationKey = useRef(crypto.randomUUID());
  const [scheduling, setScheduling] = useState(false);
  const [scheduledAt, setScheduledAt] = useState(() =>
    defaultScheduledAt ? toDatetimeLocal(defaultScheduledAt) : defaultScheduleDate(),
  );

  // Imágenes
  const [images, setImages] = useState<string[]>(() =>
    dealData.images?.length ? dealData.images : dealData.image_url ? [dealData.image_url] : [],
  );
  const [imageIdx, setImageIdx] = useState(0);
  const [cropOpen, setCropOpen] = useState(false);
  const [savingImage, setSavingImage] = useState(false);
  // Etiqueta de la última edición por URL (sobrevive a reordenaciones al eliminar)
  const [editedLabels, setEditedLabels] = useState<Record<string, string>>({});

  // Canales
  const [channels, setChannels] = useState<TelegramChannel[]>([]);
  const [channelId, setChannelId] = useState("");
  const channel = channels.find((item) => item.id === channelId);

  // Categorías
  const [categories, setCategories] = useState<string[]>([]);
  const [suggested, setSuggested] = useState<string[]>([]);
  const [selectedCat, setSelectedCat] = useState("");
  const [newCat, setNewCat] = useState("");
  const [addingCat, setAddingCat] = useState(false);

  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Versión WhatsApp: se deriva del texto de Telegram salvo que se edite a mano
  const [whatsappText, setWhatsappText] = useState("");
  const [whatsappEdited, setWhatsappEdited] = useState(false);
  const [sharing, setSharing] = useState(false);
  const whatsappSyncedFor = useRef<string | null>(null);
  const whatsappRequest = useRef(0);

  useEffect(() => {
    if (whatsappEdited || generating || text === whatsappSyncedFor.current) return;
    const request = ++whatsappRequest.current;
    if (!text.trim()) {
      whatsappSyncedFor.current = text;
      setWhatsappText("");
      return;
    }
    const timer = setTimeout(() => {
      telegramApi
        .whatsappText(text)
        .then((converted) => {
          if (request !== whatsappRequest.current) return;
          whatsappSyncedFor.current = text;
          setWhatsappText(converted);
        })
        .catch(() => {
          // Se conserva la última versión; el admin puede editarla a mano
        });
    }, 500);
    return () => clearTimeout(timer);
  }, [text, whatsappEdited, generating]);

  const handleCopyWhatsAppText = async (value: string) => {
    if (await copyWhatsAppText(value)) toast.success("Texto de WhatsApp copiado");
    else toast.error("No se pudo copiar: selecciona el texto y cópialo a mano");
  };

  const handleShareWhatsApp = async () => {
    setSharing(true);
    try {
      await shareToWhatsApp(whatsappText, images[imageIdx] ?? null);
    } finally {
      setSharing(false);
    }
  };

  const handleResyncWhatsApp = () => {
    whatsappSyncedFor.current = null;
    setWhatsappEdited(false);
  };

  // Última publicación enviada de este chollo (registro de Telegram)
  const [lastPublication, setLastPublication] = useState<TelegramPublication | null>(null);
  useEffect(() => {
    if (!dealData.deal_id) return;
    telegramApi
      .latestPublication(dealData.deal_id)
      .then(setLastPublication)
      .catch(() => setLastPublication(null));
  }, [dealData.deal_id]);

  // ── Al montar: cargar canales + categorías + generar texto ─────────────────
  useEffect(() => {
    Promise.all([telegramApi.getChannels(), telegramApi.getCategories()])
      .then(([chs, cats]) => {
        setChannels(chs);
        setChannelId(defaultChannelId(chs));
        setCategories(cats);
        const firstCat = cats[0];
        if (firstCat) setSelectedCat(firstCat);
      })
      .catch(() => toast.error("No se pudieron cargar canales/categorías"));

    if (dealData.initial_text?.trim()) {
      setText(dealData.initial_text);
      return;
    }
    handleGenerate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ── Generar / regenerar texto ──────────────────────────────────────────────
  const handleGenerate = async () => {
    setGenerating(true);
    try {
      const result = await telegramApi.generate({
        title: dealData.title,
        current_price: dealData.current_price,
        previous_price: dealData.previous_price,
        discount_percentage: dealData.discount_percentage,
        description: dealData.description,
        affiliate_url: dealData.affiliate_url,
        expires_at: dealData.expires_at,
        shipping_info: dealData.shipping_info ?? null,
        affiliate_program_id: dealData.affiliate_program_id ?? null,
      });
      setText(result.text);
      if (result.whatsapp_text !== undefined) {
        whatsappSyncedFor.current = result.text;
        setWhatsappText(result.whatsapp_text);
        setWhatsappEdited(false);
      }
      const suggestedCats =
        result.suggested_categories && result.suggested_categories.length > 0
          ? result.suggested_categories
          : extractLocalSuggestions(dealData.title, dealData.description || "", categories);
      setSuggested(suggestedCats);
    } catch {
      // Fallback local: construir el mensaje básico para que nunca se quede vacío
      const priceStr = `${dealData.current_price.toFixed(2).replace(".", ",")} €`;
      const prevPriceStr = dealData.previous_price
        ? `💶 Precio: ${priceStr} (${dealData.recommended ? "PVP recomendado" : "antes"} ${dealData.previous_price.toFixed(2).replace(".", ",")} €)\n`
        : `💶 Precio: ${priceStr}\n`;
      const descStr = dealData.description ? `✏️${dealData.description.trim()}\n\n` : "";
      const basicText = `🍄 ${dealData.title}\n\n${prevPriceStr}\n🛒 ${dealData.affiliate_url}\n\n${descStr}🔗 Todos los chollos en nuestra web\n\n`;
      setText(basicText);
      const fallbackCats = extractLocalSuggestions(
        dealData.title,
        dealData.description || "",
        categories,
      );
      setSuggested(fallbackCats);
      toast.error("Error generando sugerencias con IA. Se ha cargado la plantilla base.");
    } finally {
      setGenerating(false);
    }
  };

  // ── Insertar categoría al final del texto ──────────────────────────────────
  const appendCategory = (cat: string) => {
    if (!cat) return;
    setText((prev) => {
      const base = prev.trimEnd();
      // No duplicar si ya está
      if (base.includes(cat)) return prev;
      // Si la última línea ya es un hashtag → nueva línea sin línea en blanco
      const lastLine = base.split("\n").at(-1)?.trim() ?? "";
      const separator = lastLine.startsWith("#") ? "\n" : "\n\n";
      return base + separator + cat;
    });
    textareaRef.current?.focus();
  };

  // ── Añadir categoría nueva al catálogo ────────────────────────────────────
  const handleAddCategory = async () => {
    const cat = newCat.trim();
    if (!cat) return;
    setAddingCat(true);
    try {
      const updated = await telegramApi.addCategory(cat);
      setCategories(updated);
      setNewCat("");
      toast.success(`Categoría "${cat}" añadida al catálogo`);
    } catch {
      toast.error("Error añadiendo categoría");
    } finally {
      setAddingCat(false);
    }
  };

  const replaceCurrentImage = (newUrl: string, label: string) => {
    setImages((current) => current.map((url, index) => (index === imageIdx ? newUrl : url)));
    setEditedLabels((current) => ({ ...current, [newUrl]: label }));
  };

  const handleRotate = async () => {
    const sourceUrl = images[imageIdx];
    if (!sourceUrl) return;

    setSavingImage(true);
    try {
      const rotatedUrl = await rotateAndUploadTelegramImage(sourceUrl);
      replaceCurrentImage(rotatedUrl, "Girada");
      toast.success("Imagen girada 90° para la publicación");
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : "No se pudo girar la imagen";
      toast.error(message);
    } finally {
      setSavingImage(false);
    }
  };

  const handleRemoveImage = (index: number) => {
    if (images.length <= 1) return;
    const nextLength = images.length - 1;
    setImages((current) => current.filter((_, i) => i !== index));
    setImageIdx((current) => (index < current ? current - 1 : Math.min(current, nextLength - 1)));
  };

  const handleAcceptCrop = async (crop: CropArea) => {
    const sourceUrl = images[imageIdx];
    if (!sourceUrl) return;

    setSavingImage(true);
    try {
      const croppedUrl = await cropAndUploadTelegramImage(sourceUrl, crop);
      replaceCurrentImage(croppedUrl, "Recortada");
      setCropOpen(false);
      toast.success("Recorte guardado para la publicación");
    } catch (error: unknown) {
      const message = error instanceof Error ? error.message : "No se pudo guardar el recorte";
      toast.error(message);
    } finally {
      setSavingImage(false);
    }
  };

  // ── Publicar ───────────────────────────────────────────────────────────────
  const handlePublish = async (repeat = false) => {
    if (!text.trim()) {
      toast.error("El mensaje está vacío");
      return;
    }
    if (!channelId) {
      toast.error("Selecciona un canal");
      return;
    }

    const tooLong = captionProblem(text, images.length > 0);
    if (tooLong) {
      toast.error(tooLong);
      return;
    }

    if (repeat) publicationKey.current = crypto.randomUUID();
    setPublishing(true);
    try {
      const selectedImage = images[imageIdx] ?? null;
      // Solo si corresponde al texto que se publica (editado a mano o ya
      // sincronizado); si no, la API la deriva del texto de Telegram.
      const whatsappUpToDate = whatsappEdited || whatsappSyncedFor.current === text;
      const whatsapp = whatsappUpToDate && whatsappText.trim() ? whatsappText : null;
      const result = await telegramApi.notify({
        text,
        image_url: selectedImage,
        channel_id: channelId,
        deal_id: dealData.deal_id ?? null,
        affiliate_url: dealData.affiliate_url,
        whatsapp_text: whatsapp,
        // Tarjeta de oferta: la API compone la imagen con estos datos y la foto elegida.
        current_price: dealData.current_price,
        previous_price: dealData.previous_price ?? null,
        discount_percentage: dealData.discount_percentage ?? null,
        store_name: dealData.store_name ?? null,
        publication_key: publicationKey.current,
        confirm_repeat: repeat,
      });
      const notify = result.unconfirmed ? toast.warning : toast.success;
      notify(result.unconfirmed ? "Envío sin confirmar" : "✅ Publicado en Telegram", {
        description: result.unconfirmed
          ? "Telegram no respondió. Se comprobará solo y el resultado quedará en el panel. No lo repitas."
          : whatsappNotice(result),
        duration: 15_000,
        action: whatsapp
          ? { label: "Copiar WhatsApp", onClick: () => void handleCopyWhatsAppText(whatsapp) }
          : undefined,
      });
      onClose();
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : "Error desconocido";
      toast.error("Telegram: " + msg, {
        ...(isAlreadyPublished(e) && {
          duration: 15_000,
          action: { label: "Publicar otra vez", onClick: () => void handlePublish(true) },
        }),
      });
    } finally {
      setPublishing(false);
    }
  };

  const handleSchedule = async () => {
    if (!onSchedule || !text.trim()) return;
    if (text.length > 4096) {
      toast.error("El mensaje de Telegram supera los 4096 caracteres");
      return;
    }
    const tooLong = captionProblem(text, images.length > 0);
    if (tooLong) {
      toast.error(tooLong);
      return;
    }
    if (!channelId) {
      toast.error("Selecciona un canal");
      return;
    }
    if (!scheduledAt) {
      toast.error("Selecciona la fecha y hora de publicación");
      return;
    }
    const date = new Date(scheduledAt);
    if (Number.isNaN(date.getTime()) || date <= new Date()) {
      toast.error("La fecha programada debe estar en el futuro");
      return;
    }
    const expiresAt = dealData.expires_at ? new Date(dealData.expires_at) : null;
    if (expiresAt && !Number.isNaN(expiresAt.getTime()) && date >= expiresAt) {
      toast.error("La publicación debe programarse antes de que caduque el chollo");
      return;
    }

    if (images.length > MAX_TELEGRAM_IMAGES) {
      toast.error(
        `Máximo ${MAX_TELEGRAM_IMAGES} imágenes: elimina ${images.length - MAX_TELEGRAM_IMAGES} antes de programar`,
      );
      return;
    }

    setScheduling(true);
    try {
      const saved = await onSchedule({
        text,
        image_url: images[imageIdx] ?? null,
        images,
        scheduled_at: date.toISOString(),
        telegram_channel_id: channelId,
      });
      if (saved) onClose();
    } finally {
      setScheduling(false);
    }
  };

  const imageActionCls =
    "flex min-h-8 items-center gap-1.5 border border-surface-700 px-2.5 font-mono text-[10px] font-bold uppercase text-cyan-glow transition-colors hover:border-cyan-glow hover:bg-cyan-glow/10 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-cyan-glow disabled:opacity-50";

  const inputCls =
    "w-full bg-surface-900 border border-surface-700 px-3 py-2 font-mono text-sm outline-none focus:border-cyan-glow";

  return (
    // Overlay
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Fondo semitransparente clickeable para cerrar */}
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />

      {/* Panel lateral */}
      <div className="relative z-10 w-full max-w-lg bg-surface-800 border-l border-surface-700 flex flex-col h-full overflow-y-auto">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-surface-700 shrink-0">
          <div className="flex items-center gap-2">
            <Send className="size-4 text-cyan-glow" />
            <span className="font-mono text-sm uppercase text-cyan-glow font-bold">
              Publicar o programar Telegram
            </span>
          </div>
          <button onClick={onClose} className="p-1 hover:text-alert-red">
            <X className="size-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {/* ── Mensaje ─────────────────────────────────────────────────── */}
          <div>
            <div className="flex items-center justify-between mb-1">
              <span className="font-mono text-[10px] uppercase text-muted-foreground">Mensaje</span>
              <button
                type="button"
                onClick={handleGenerate}
                disabled={generating}
                className="font-mono text-[10px] text-cyan-glow hover:underline flex items-center gap-1 disabled:opacity-50"
              >
                {generating && <Loader2 className="size-3 animate-spin" />}
                {generating ? "Generando..." : "↺ Regenerar"}
              </button>
            </div>
            {lastPublication && (
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border border-surface-700 bg-surface-900 px-3 py-2 font-mono text-[10px] text-muted-foreground">
                <span>
                  Última publicación: {new Date(lastPublication.sent_at).toLocaleString("es-ES")}
                  {lastPublication.price != null && <> · {formatPrice(lastPublication.price)}</>}
                </span>
                <button
                  type="button"
                  onClick={() => setText(lastPublication.repriced_text ?? lastPublication.text)}
                  className="text-cyan-glow hover:underline"
                >
                  {lastPublication.repriced_text
                    ? "Usar la última publicación (precio actual)"
                    : "Usar la última publicación (revisa el precio)"}
                </button>
              </div>
            )}
            {generating ? (
              <div className="flex items-center justify-center h-40 border border-surface-700 bg-surface-900">
                <Loader2 className="size-5 animate-spin text-cyan-glow" />
              </div>
            ) : (
              <textarea
                ref={textareaRef}
                value={text}
                onChange={(e) => setText(e.target.value)}
                rows={12}
                className={inputCls + " resize-y text-xs leading-relaxed"}
                placeholder="El texto del post aparecerá aquí..."
              />
            )}
          </div>

          {/* ── Versión WhatsApp ────────────────────────────────────────── */}
          <div className="border border-surface-700 p-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label
                htmlFor="whatsapp-text"
                className="font-mono text-[10px] uppercase text-cyan-glow"
              >
                Versión WhatsApp
              </label>
              {whatsappEdited && (
                <button
                  type="button"
                  onClick={handleResyncWhatsApp}
                  className="font-mono text-[10px] text-cyan-glow hover:underline"
                >
                  ↺ Sincronizar con Telegram
                </button>
              )}
            </div>
            <textarea
              id="whatsapp-text"
              value={whatsappText}
              onChange={(e) => {
                setWhatsappText(e.target.value);
                setWhatsappEdited(true);
              }}
              rows={8}
              className={inputCls + " resize-y text-xs leading-relaxed"}
              placeholder="La versión para WhatsApp aparecerá aquí..."
            />
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => void handleCopyWhatsAppText(whatsappText)}
                disabled={!whatsappText.trim()}
                className={imageActionCls}
              >
                <Copy className="size-3.5" />
                Copiar
              </button>
              <button
                type="button"
                onClick={handleShareWhatsApp}
                disabled={!whatsappText.trim() || sharing}
                className={imageActionCls}
              >
                {sharing ? (
                  <Loader2 className="size-3.5 animate-spin" />
                ) : (
                  <Share2 className="size-3.5" />
                )}
                Compartir en WhatsApp
              </button>
            </div>
            <p className="font-mono text-[10px] text-muted-foreground">
              Al publicar sale sola en el Canal de WhatsApp (si la publicación automática está
              activa para este canal) o llega al canal Admin de Telegram para copiarla. «Compartir»
              abre WhatsApp con imagen y texto; elige tu Canal.
            </p>
          </div>

          {/* ── Selector de imagen ──────────────────────────────────────── */}
          {images.length > 0 && (
            <div>
              <div className="mb-2 flex items-center justify-between gap-3">
                <span className="flex items-center gap-1.5 font-mono text-[10px] uppercase text-muted-foreground">
                  Imagen ({imageIdx + 1} / {images.length})
                  {editedLabels[images[imageIdx] ?? ""] && (
                    <span className="flex items-center gap-1 text-cyan-glow">
                      <Check className="size-3" /> {editedLabels[images[imageIdx] ?? ""]}
                    </span>
                  )}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={handleRotate}
                    disabled={savingImage}
                    title="Girar 90° a la derecha"
                    className={imageActionCls}
                  >
                    <RotateCw className="size-3.5" />
                    Girar 90°
                  </button>
                  <button
                    type="button"
                    onClick={() => setCropOpen(true)}
                    disabled={savingImage}
                    className={imageActionCls}
                  >
                    <Crop className="size-3.5" />
                    Recortar
                  </button>
                  <button
                    type="button"
                    onClick={() => handleRemoveImage(imageIdx)}
                    disabled={savingImage || images.length <= 1}
                    aria-label="Eliminar imagen actual"
                    title="Eliminar imagen actual"
                    className={`${imageActionCls} text-alert-red hover:border-alert-red hover:bg-alert-red/10`}
                  >
                    <Trash2 className="size-3.5" />
                  </button>
                </div>
              </div>
              {images.length > MAX_TELEGRAM_IMAGES && (
                <p className="mb-2 font-mono text-[10px] text-alert-red">
                  Máximo {MAX_TELEGRAM_IMAGES} imágenes para programar: elimina{" "}
                  {images.length - MAX_TELEGRAM_IMAGES}.
                </p>
              )}
              <div className="relative border border-surface-700 bg-surface-900 aspect-video overflow-hidden">
                <img
                  src={images[imageIdx]}
                  alt="Vista previa de la imagen seleccionada"
                  className="w-full h-full object-contain"
                />
                {images.length > 1 && (
                  <>
                    <button
                      type="button"
                      onClick={() => setImageIdx((i) => Math.max(0, i - 1))}
                      disabled={imageIdx === 0}
                      className="absolute left-1 top-1/2 -translate-y-1/2 bg-surface-900/80 p-1 hover:text-cyan-glow disabled:opacity-30"
                    >
                      <ChevronLeft className="size-4" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setImageIdx((i) => Math.min(images.length - 1, i + 1))}
                      disabled={imageIdx === images.length - 1}
                      className="absolute right-1 top-1/2 -translate-y-1/2 bg-surface-900/80 p-1 hover:text-cyan-glow disabled:opacity-30"
                    >
                      <ChevronRight className="size-4" />
                    </button>
                  </>
                )}
              </div>
              {/* Miniaturas */}
              {images.length > 1 && (
                <div className="flex gap-1 mt-2 overflow-x-auto">
                  {images.map((url, i) => (
                    <div key={`${i}-${url}`} className="relative shrink-0">
                      <button
                        type="button"
                        onClick={() => setImageIdx(i)}
                        aria-label={`Seleccionar imagen ${i + 1}`}
                        className={`block w-12 h-12 border-2 overflow-hidden ${
                          i === imageIdx ? "border-cyan-glow" : "border-surface-700"
                        }`}
                      >
                        <img src={url} alt="" className="w-full h-full object-cover" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRemoveImage(i)}
                        disabled={savingImage}
                        aria-label={`Eliminar imagen ${i + 1}`}
                        className="absolute right-0 top-0 bg-surface-900/90 p-0.5 text-alert-red opacity-70 hover:opacity-100 focus-visible:opacity-100 disabled:hidden"
                      >
                        <X className="size-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* ── Canal destino ────────────────────────────────────────────── */}
          <div>
            <label
              htmlFor="telegram-channel"
              className="font-mono text-[10px] uppercase text-muted-foreground block mb-1"
            >
              Canal destino
            </label>
            <select
              id="telegram-channel"
              value={channelId}
              onChange={(e) => setChannelId(e.target.value)}
              className={inputCls}
            >
              {channels.length === 0 && <option value="">Sin canales configurados</option>}
              {channels.length > 0 && !channelId && <option value="">Elige un canal</option>}
              {channels.map((ch) => (
                <option key={ch.id} value={ch.id}>
                  {channelLabel(ch)}
                </option>
              ))}
            </select>
          </div>

          {/* ── Categorías ───────────────────────────────────────────────── */}
          <div className="border border-surface-700 p-3 space-y-3">
            <span className="font-mono text-[10px] uppercase text-cyan-glow block">
              Categorías del canal
            </span>

            {/* Sugeridas por IA */}
            {suggested.length > 0 && (
              <div>
                <span className="font-mono text-[10px] text-muted-foreground block mb-1">
                  Sugeridas por IA:
                </span>
                <div className="flex flex-wrap gap-1">
                  {suggested.map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => appendCategory(cat)}
                      className="font-mono text-[10px] px-2 py-1 bg-cyan-glow/10 text-cyan-glow border border-cyan-glow/30 hover:bg-cyan-glow/20"
                    >
                      {cat}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Catálogo completo */}
            <div className="flex gap-2">
              <select
                value={selectedCat}
                onChange={(e) => setSelectedCat(e.target.value)}
                className={inputCls + " flex-1"}
              >
                {categories.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={() => appendCategory(selectedCat)}
                className="border border-surface-700 px-3 font-mono text-xs hover:border-cyan-glow whitespace-nowrap"
              >
                Añadir
              </button>
            </div>

            {/* Nueva categoría */}
            <div className="flex gap-2">
              <input
                type="text"
                placeholder="#NuevaCategoria"
                value={newCat}
                onChange={(e) => setNewCat(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleAddCategory();
                  }
                }}
                className={inputCls + " flex-1"}
              />
              <button
                type="button"
                onClick={handleAddCategory}
                disabled={addingCat || !newCat.trim()}
                className="border border-surface-700 px-3 font-mono text-xs hover:border-cyan-glow disabled:opacity-50 flex items-center gap-1"
              >
                {addingCat ? (
                  <Loader2 className="size-3 animate-spin" />
                ) : (
                  <Plus className="size-3" />
                )}
                Nueva
              </button>
            </div>
          </div>
        </div>

        {/* Footer fijo */}
        <div className="shrink-0 px-5 py-4 border-t border-surface-700 space-y-3">
          <p role="status" className="text-sm">
            Destino:{" "}
            <strong className="text-cyan-glow">
              {channel ? channelLabel(channel) : "elige un canal"}
            </strong>
          </p>
          {onSchedule && (
            <div className="border border-cyan-glow/40 bg-cyan-glow/5 p-3 space-y-2">
              <label className="font-mono text-[10px] uppercase text-cyan-glow block">
                Fecha y hora programada
              </label>
              <input
                type="datetime-local"
                aria-label="Fecha y hora programada"
                step={300}
                min={toDatetimeLocal(new Date().toISOString())}
                max={dealData.expires_at ? toDatetimeLocal(dealData.expires_at) : undefined}
                value={scheduledAt}
                onChange={(event) => setScheduledAt(event.target.value)}
                className={inputCls}
              />
              <p className="font-mono text-[10px] text-muted-foreground">
                Se publicará en {channel?.name ?? "el canal seleccionado"} tras verificar precio y
                stock cuando sea posible. La web se programará si sus datos están completos; si
                faltan datos podrás corregirlos después en Planificación.
              </p>
              <button
                type="button"
                onClick={handleSchedule}
                disabled={
                  scheduling ||
                  publishing ||
                  generating ||
                  savingImage ||
                  !text.trim() ||
                  !scheduledAt ||
                  !channelId
                }
                className="w-full border border-cyan-glow text-cyan-glow font-mono text-sm font-bold py-3 flex items-center justify-center gap-2 hover:bg-cyan-glow/10 disabled:opacity-50"
              >
                {scheduling ? (
                  <Loader2 className="size-4 animate-spin" />
                ) : (
                  <CalendarClock className="size-4" />
                )}
                {scheduling ? "PROGRAMANDO..." : "PROGRAMAR Y GUARDAR"}
              </button>
            </div>
          )}
          <button
            type="button"
            onClick={() => void handlePublish()}
            disabled={publishing || scheduling || savingImage || !text.trim() || !channelId}
            className="w-full bg-cyan-glow text-surface-900 font-mono text-sm font-bold py-3 flex items-center justify-center gap-2 hover:bg-foreground disabled:opacity-50"
          >
            {publishing ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
            {publishing ? "PUBLICANDO..." : "🚀 PUBLICAR AHORA"}
          </button>
        </div>
      </div>

      {cropOpen && images[imageIdx] && (
        <TelegramImageCropper
          imageUrl={images[imageIdx]}
          saving={savingImage}
          onAccept={handleAcceptCrop}
          onCancel={() => setCropOpen(false)}
        />
      )}
    </div>
  );
}
