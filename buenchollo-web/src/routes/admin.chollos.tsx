/** Ruta admin de gestión de chollos.
 *
 *  Orquesta las piezas de features/admin (TD-03): el listado y catálogos
 *  viven en useAdminDeals, las operaciones de imágenes en useDealImages,
 *  las transformaciones del formulario en deal-form.ts y la presentación
 *  en AmazonAutofillPanel / DealFormPanel / AdminDealsTable /
 *  DuplicateDealDialog. Aquí queda solo el flujo: autofill → form →
 *  guardar (con conflicto 409) → Telegram.
 */
import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { readLocal, writeLocal } from "@/lib/storage";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  dealsService,
  isDuplicateDealError,
  type DealDetailData,
  type ExistingDealConflict,
  type DealCreatePayload,
  type DealUpdatePayload,
} from "@/services/api/deals";
import { productsApi, type AmazonPreviewResponse } from "@/services/api/products";
import {
  affiliatesApi,
  type ImportRequest,
  type ImportResponse,
  type ReadinessResponse,
} from "@/services/api/affiliates";
import { calculateDiscount, toDatetimeLocal } from "@/lib/format";
import { errorMessage } from "@/lib/errors";
import { dealFormSchema } from "@/lib/validation/deals";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/hooks/useAuth";
import type { TelegramScheduleRequest } from "@/features/telegram/components/TelegramPanel";
import type { TelegramGenerateRequest } from "@/services/api/telegram";
import { DEFAULT_AI_PROVIDER, isAiProvider, type AiProvider } from "@/lib/ai-providers";
import {
  applyEnrichment,
  applyImport,
  summarizeImportedDescription,
  buildDealPayload,
  dealToForm,
  emptyForm,
  isAmazonProductReference,
  isNetworkForm,
  resolveCategorySelection,
  resolveConflict,
  type DealForm,
  type ImportConflict,
} from "@/features/admin/deal-form";
import { AffiliateImportPanel } from "@/features/admin/components/AffiliateImportPanel";
import { NetworkDealSection } from "@/features/admin/components/NetworkDealSection";
import { useAdminDeals } from "@/features/admin/hooks/useAdminDeals";
import { useDealImages } from "@/features/admin/hooks/useDealImages";
import { useTelegramHandoff } from "@/features/admin/hooks/useTelegramHandoff";
import { TelegramHandoffPanel } from "@/features/admin/components/TelegramHandoffPanel";
import { AmazonAutofillPanel } from "@/features/admin/components/AmazonAutofillPanel";
import { DealFormPanel } from "@/features/admin/components/DealFormPanel";
import { DealTelegramDraftSection } from "@/features/admin/components/DealTelegramDraftSection";
import { AdminDealsTable } from "@/features/admin/components/AdminDealsTable";
import { AdminDealsFilters } from "@/features/admin/components/AdminDealsFilters";
import { DuplicateDealDialog } from "@/features/admin/components/DuplicateDealDialog";
import { ScheduledDealsCalendar } from "@/features/admin/components/ScheduledDealsCalendar";
import {
  scheduledDealsService,
  type ScheduledDealCreatePayload,
} from "@/services/api/scheduled-deals";
import { ApiError } from "@/services/api/client";

export const Route = createFileRoute("/admin/chollos")({
  validateSearch: (search: Record<string, unknown>) => ({
    edit: typeof search.edit === "string" ? search.edit : undefined,
  }),
  component: AdminDeals,
});

function AdminDeals() {
  const { user } = useAuth();
  const {
    deals,
    statusFilter,
    setStatusFilter,
    search,
    setSearch,
    counts,
    hasMore,
    loading,
    loadMore,
    stores,
    cats,
    subcats,
    load,
    remove,
  } = useAdminDeals();
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<DealDetailData | null>(null);
  const [form, setForm] = useState<DealForm>(emptyForm);
  const [amazonUrl, setAmazonUrl] = useState("");
  const [autofilling, setAutofilling] = useState(false);
  const telegram = useTelegramHandoff();
  const { openWith: openTelegramPanelWith, openFromDeal: openTelegramPanelFromDeal } = telegram;
  const [calendarRefresh, setCalendarRefresh] = useState(0);
  const [calendarDealId, setCalendarDealId] = useState<string | null>(null);
  const [aiProvider, setAiProvider] = useState<AiProvider>(() => {
    if (typeof window === "undefined") return DEFAULT_AI_PROVIDER;
    const stored = readLocal("buenchollo_ai_provider");
    return isAiProvider(stored) ? stored : DEFAULT_AI_PROVIDER;
  });
  const images = useDealImages(form, setForm, user?.id);
  // Redes de afiliación (Awin / Tradedoubler): resultado de la última
  // importación, conflictos con lo editado a mano y validación del backend.
  const [importResult, setImportResult] = useState<ImportResponse | null>(null);
  const [importRequest, setImportRequest] = useState<ImportRequest | null>(null);
  const [importConflicts, setImportConflicts] = useState<ImportConflict[]>([]);
  const [readiness, setReadiness] = useState<ReadinessResponse | null>(null);
  const networkForm = isNetworkForm(form);
  const nav = useNavigate();
  const handleCalendarOpen = useCallback(() => setCalendarDealId(null), []);
  const handleCalendarChanged = useCallback(() => {
    load();
    setCalendarRefresh((value) => value + 1);
  }, [load]);

  const handleAiProviderChange = (newProvider: AiProvider) => {
    setAiProvider(newProvider);
    if (typeof window !== "undefined") {
      writeLocal("buenchollo_ai_provider", newProvider);
    }
  };

  /** Diálogo de conflicto cuando el backend devuelve 409 DUPLICATE_DEAL.
   *  Guardamos también el payload original para poder reintentar como
   *  UPDATE sobre el deal existente si el admin elige "Sobrescribir". */
  const [duplicateConflict, setDuplicateConflict] = useState<{
    existing_deal: ExistingDealConflict;
    pendingPayload?: DealCreatePayload;
    /** Enlace del autorrelleno, para «Programar de nuevo». */
    url?: string;
  } | null>(null);
  /** Chollo existente (borrador, «Sin oferta» o publicado que se vuelve a
   *  programar) que el autorrelleno reaprovecha: se actualiza ese registro
   *  con los datos nuevos en vez de crear otro. */
  const [reuseDealId, setReuseDealId] = useState<string | null>(null);

  // ?edit=<id> (botón EDITAR de la página del chollo): se pide por id porque el
  // listado solo trae los más recientes y un chollo antiguo no estaría en él.
  const { edit: editId } = Route.useSearch();
  useEffect(() => {
    if (!editId) return;
    dealsService
      .getAdminById(editId)
      .then(startEdit)
      .catch((e: unknown) => toast.error(errorMessage(e)));
  }, [editId]);

  // El formulario se pinta encima de la tabla: al abrirlo desde una fila de
  // abajo hay que llevarlo a la vista o parece que EDITAR no hace nada.
  const formRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (showForm) formRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [showForm, editing]);

  const startNew = () => {
    setEditing(null);
    setReuseDealId(null);
    setForm(emptyForm());
    setImportResult(null);
    setImportConflicts([]);
    setShowForm(true);
  };
  const startEdit = (d: DealDetailData) => {
    if (d.status === "scheduled") {
      setShowForm(false);
      setCalendarDealId(d.id);
      return;
    }
    setEditing(d);
    setReuseDealId(null);
    setForm(dealToForm(d));
    setImportConflicts([]);
    setShowForm(true);
  };

  /** Awin / Tradedoubler: con los datos del catálogo, la IA propone descripción
   *  corta, descripción larga, post de Telegram y categoría (como en Amazon).
   *  Solo rellena lo vacío o lo que sigue igual que en el catálogo. Si la IA
   *  falla o no responde a tiempo, la importación ya está hecha: se avisa y la
   *  descripción del catálogo se resume (nunca la ficha entera de la tienda).
   *  La IA puede tardar hasta un minuto: si mientras tanto el formulario ya es
   *  otro (cerrado, otro chollo u otra importación), la respuesta se descarta.
   *  `importToken` es el `import_snapshot` de esta importación (misma referencia
   *  mientras el formulario siga siendo el suyo). */
  const enrichImported = async (
    offer: NonNullable<ImportResponse["offer"]>,
    importToken: DealForm["import_snapshot"],
  ) => {
    const isSameImport = (f: DealForm) => importToken !== null && f.import_snapshot === importToken;
    try {
      const ai = await productsApi.enrich(
        {
          title: (offer.title ?? "").slice(0, 300),
          description: (offer.description ?? "").slice(0, 10_000),
          brand: (offer.brand ?? "").slice(0, 120),
          category_hint: (offer.category_hint ?? "").slice(0, 200),
        },
        aiProvider,
      );
      const category =
        typeof ai?.category_id === "string" && ai.category_id
          ? resolveCategorySelection(ai.category_id, ai.subcategory_id ?? "", cats, subcats)
          : { category_id: "", subcategory_id: "" };
      setForm((f) => (isSameImport(f) ? applyEnrichment(f, ai, category) : f));
      if (ai?.copy_ok === true) toast.success("Textos y categoría propuestos por la IA");
      else toast.warning("La IA no ha escrito los textos: descripción del catálogo resumida");
    } catch (e: unknown) {
      setForm((f) => (isSameImport(f) ? summarizeImportedDescription(f) : f));
      toast.warning("La IA no ha podido proponer textos: " + errorMessage(e));
    }
  };

  /** Awin / Tradedoubler: importa y rellena el formulario SIN publicar ni
   *  abrir Telegram. Lo editado a mano no se pisa (se listan conflictos). */
  const runAffiliateImport = async (req: ImportRequest) => {
    setAutofilling(true);
    try {
      const result = await affiliatesApi.importOffer(req);
      setImportRequest(req);
      setImportResult(result);
      setImportConflicts([]);
      if (result.status === "use_amazon_flow") {
        toast.info("Es un enlace de Amazon: usa AUTOCOMPLETAR");
        return;
      }
      if (!result.offer) {
        toast.warning(result.message);
        return;
      }
      setReuseDealId(null);
      const base = showForm ? form : emptyForm();
      const applied = applyImport(base, result);
      setForm({ ...applied.form, status: editing ? applied.form.status : "draft" });
      setImportConflicts(applied.conflicts);
      if (!showForm) {
        setEditing(null);
        setShowForm(true);
      }
      toast.success(
        result.stage === "product_imported" ? "Producto importado (borrador)" : "Enlace generado",
      );
      if (result.stage === "product_imported" && result.offer.title) {
        await enrichImported(result.offer, applied.form.import_snapshot);
      }
    } catch (e: unknown) {
      toast.error(errorMessage(e));
    } finally {
      setAutofilling(false);
    }
  };

  const autofill = () => {
    const url = amazonUrl.trim();
    if (!url) {
      toast.error("Introduce una URL");
      return;
    }
    if (isAmazonProductReference(url)) {
      void autofillFromAmazon(url);
      return;
    }
    void runAffiliateImport({ url });
  };

  const linkOnly = () => {
    const url = amazonUrl.trim();
    if (!url) {
      toast.error("Introduce una URL");
      return;
    }
    if (isAmazonProductReference(url)) {
      toast.info("En Amazon el enlace afiliado ya lo genera AUTOCOMPLETAR");
      return;
    }
    void runAffiliateImport({ url, link_only: true });
  };

  const retryImport = (extra: Partial<ImportRequest>) => {
    if (!importRequest) return;
    void runAffiliateImport({
      ...importRequest,
      link_only: false,
      program_id: importResult?.program?.id ?? importRequest.program_id,
      ...extra,
    });
  };

  const openExistingDeal = (dealId: string) => {
    dealsService
      .getAdminById(dealId)
      .then(startEdit)
      .catch((e: unknown) => toast.error(errorMessage(e)));
  };

  const autofillFromAmazon = async (url: string, options?: { reuseExisting?: boolean }) => {
    setAutofilling(true);
    try {
      let d: AmazonPreviewResponse;
      try {
        d = await productsApi.previewFromUrl(url, aiProvider, options);
      } catch (e: unknown) {
        // El backend corta antes de gastar en IA si el ASIN está programado o
        // publicado. Sin pendingPayload (aún no hay formulario que
        // sobrescribir) y sin abrir el panel de Telegram (evita la llamada a
        // telegram/generate). Borradores y «Sin oferta» no cortan.
        if (isDuplicateDealError(e)) {
          setDuplicateConflict({ existing_deal: e.data.existing_deal, url });
          return;
        }
        throw e;
      }
      setReuseDealId(d.existing_deal_id ?? null);
      const amazonStore = stores.find((s) => s.name.toLowerCase().includes("amazon"));
      const categorySelection = resolveCategorySelection(
        d.category_id ?? "",
        d.subcategory_id ?? "",
        cats,
        subcats,
      );

      setForm((f) => ({
        ...f,
        title: d.title || f.title,
        short_description: d.short_description || f.short_description,
        description: d.long_description || f.description,
        image_url: d.image_url || f.image_url,
        images: d.images.length > 0 ? d.images : d.image_url ? [d.image_url] : f.images,
        brand: d.brand || f.brand,
        current_price: d.current_price ? String(d.current_price) : f.current_price,
        previous_price: d.original_price ? String(d.original_price) : f.previous_price,
        affiliate_url: url,
        store_id: amazonStore?.id ?? f.store_id,
        category_id: categorySelection.category_id,
        subcategory_id: categorySelection.subcategory_id,
        expires_at: d.expires_at ? toDatetimeLocal(d.expires_at) : "",
        telegram_text: d.telegram_text || f.telegram_text,
        external_id: d.asin || f.external_id,
        show_keepa_chart: !!d.asin || f.show_keepa_chart,
      }));

      if (!showForm) {
        setEditing(null);
        setShowForm(true);
      }
      toast.success("Datos importados desde tu NAS");

      const allImages = d.images.length > 0 ? d.images : d.image_url ? [d.image_url] : [];
      await openTelegramPanelWith(
        {
          title: d.title || "",
          current_price: d.current_price || 0,
          previous_price: d.original_price || null,
          discount_percentage: d.discount_percentage || null,
          description: d.telegram_text || d.short_description || null,
          affiliate_url: url,
          expires_at: d.expires_at,
          images: allImages,
          image_url: allImages[0] ?? null,
          store_name: amazonStore?.name ?? "Amazon",
        },
        true,
      );
    } catch (e: unknown) {
      toast.error("Error desde el NAS: " + errorMessage(e));
    } finally {
      setAutofilling(false);
    }
  };

  /** Datos del post de Telegram a partir del formulario actual. */
  const telegramRequestFromForm = (): TelegramGenerateRequest => {
    const current = parseFloat(form.current_price) || 0;
    const previous = form.previous_price ? parseFloat(form.previous_price) : null;
    return {
      title: form.title,
      current_price: current,
      previous_price: previous,
      discount_percentage: calculateDiscount(current, previous),
      description: form.telegram_text || form.short_description || null,
      affiliate_url: form.affiliate_url,
      expires_at: form.expires_at ? new Date(form.expires_at).toISOString() : null,
      // Contexto para que la IA reescriba la línea ✏️ (Editar chollo).
      copy_context: (form.description || form.short_description || "").slice(0, 10_000) || null,
      ...(networkForm
        ? {
            shipping_info: form.shipping_info || null,
            affiliate_program_id: form.affiliate_program_id || null,
          }
        : {}),
    };
  };

  /** Abre el panel a partir del formulario actual. Al editar, con el borrador guardado. */
  const openTelegramPanelFromForm = async () => {
    const allImages = form.images.filter(Boolean);
    if (form.image_url && !allImages.includes(form.image_url)) allImages.unshift(form.image_url);
    await openTelegramPanelWith(
      {
        ...telegramRequestFromForm(),
        deal_id: editing?.id ?? null,
        initial_text: editing ? form.telegram_post : null,
        images: allImages,
        image_url: allImages[0] ?? null,
        store_name: stores.find((s) => s.id === form.store_id)?.name ?? null,
      },
      !editing && !networkForm,
    );
  };

  const scheduleFromTelegram = async (request: TelegramScheduleRequest): Promise<boolean> => {
    if (!user) return false;

    const parsed = dealFormSchema.safeParse({
      title: form.title,
      affiliate_url: form.affiliate_url,
      current_price: form.current_price,
      previous_price: form.previous_price,
      short_description: form.short_description,
      description: form.description,
    });
    if (!form.title.trim()) {
      toast.error("El título no puede estar vacío");
      return false;
    }
    const categorySelection = resolveCategorySelection(
      form.category_id,
      form.subcategory_id,
      cats,
      subcats,
    );
    const asin = form.external_id.trim().toUpperCase();
    const validAsin = /^[A-Z0-9]{10}$/.test(asin);
    const categoryExists = cats.some((cat) => cat.id === categorySelection.category_id);
    const webReady =
      parsed.success && validAsin && categoryExists && form.affiliate_url.length <= 2048;

    // Usamos la lista editada en el panel (fotos eliminadas, recortadas o volteadas
    // ya sustituidas) para no sumar la versión editada a las originales.
    const selectedImages = request.images.filter(Boolean);
    if (request.image_url) {
      const existingIndex = selectedImages.indexOf(request.image_url);
      if (existingIndex >= 0) selectedImages.splice(existingIndex, 1);
      selectedImages.unshift(request.image_url);
    }
    const scheduledForm: DealForm = {
      ...form,
      ...categorySelection,
      status: "scheduled",
      scheduled_for: toDatetimeLocal(request.scheduled_at),
      telegram_text: request.text,
      image_url: request.image_url ?? form.image_url,
      images: selectedImages,
    };
    const payload = buildDealPayload(scheduledForm, null);
    const offerPrice = Number(form.current_price);
    const regularPrice = form.previous_price ? Number(form.previous_price) : null;
    const storeName = stores.find((store) => store.id === form.store_id)?.name ?? "Amazon";
    const scheduledPayload: ScheduledDealCreatePayload = {
      asin: validAsin ? asin : null,
      title: payload.title,
      slug: payload.slug,
      description_web: (payload.description ?? "").slice(0, 10_000),
      short_description: payload.short_description,
      telegram_text: request.text,
      telegram_channel_id: request.telegram_channel_id,
      offer_price: Number.isFinite(offerPrice) && offerPrice > 0 ? offerPrice : 0,
      regular_price:
        regularPrice && Number.isFinite(regularPrice) && regularPrice > 0 ? regularPrice : null,
      discount_percentage: Number.isFinite(payload.discount_percentage ?? 0)
        ? Math.max(0, Math.min(100, payload.discount_percentage ?? 0))
        : 0,
      image_url: payload.image_url && payload.image_url.length <= 2048 ? payload.image_url : null,
      images: (payload.images ?? []).filter((image) => image.length <= 2048).slice(0, 20),
      affiliate_url: payload.affiliate_url.slice(0, 2048),
      store_name: storeName.slice(0, 100),
      store_id: stores.some((store) => store.id === payload.store_id) ? payload.store_id : null,
      category_id: categoryExists ? categorySelection.category_id : null,
      subcategory_id: categoryExists ? categorySelection.subcategory_id : null,
      brand: payload.brand?.slice(0, 100) ?? null,
      shipping_info: payload.shipping_info?.slice(0, 200) ?? null,
      expires_at: payload.expires_at,
      scheduled_at: request.scheduled_at,
      source: "manual",
      show_keepa_chart: payload.show_keepa_chart,
      web_ready: webReady,
      deal_id: reuseDealId,
    };

    try {
      const scheduled = await scheduledDealsService.create(scheduledPayload);
      setReuseDealId(null);
      setForm(scheduledForm);
      setShowForm(false);
      setCalendarRefresh((value) => value + 1);
      load();
      if (scheduled.web_ready) {
        toast.success("Telegram y web programados correctamente");
      } else {
        setCalendarDealId(scheduled.deal_id);
        toast.warning(
          "TELEGRAM PROGRAMADO · WEB PENDIENTE: corrige el título, la categoría u otros datos en Planificación antes de la hora programada.",
          { duration: 15000 },
        );
      }
      return true;
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        toast.error("No se puede programar: falta actualizar o reiniciar la API");
        return false;
      }
      toast.error(errorMessage(error));
      return false;
    }
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;

    const parsed = dealFormSchema.safeParse({
      title: form.title,
      affiliate_url: form.affiliate_url,
      current_price: form.current_price,
      previous_price: form.previous_price,
      short_description: form.short_description,
      description: form.description,
    });
    if (!parsed.success) {
      toast.error(parsed.error.issues[0]?.message ?? "Datos inválidos");
      return;
    }
    if (networkForm && form.status !== "draft" && readiness && !readiness.ready) {
      toast.error("Aún no cumple las reglas de publicación: guárdalo como BORRADOR");
      return;
    }
    // En chollos de redes la categoría la elige una persona: sin "Varios" por defecto.
    const categorySelection =
      networkForm && !form.category_id
        ? { category_id: "", subcategory_id: "" }
        : resolveCategorySelection(form.category_id, form.subcategory_id, cats, subcats);

    const formToSave = { ...form, ...categorySelection };
    const payload = buildDealPayload(formToSave, editing);
    try {
      if (!editing && form.status === "scheduled") {
        if (!form.scheduled_for) {
          toast.error("Indica la fecha y hora de publicación");
          return;
        }
        const asin = form.external_id.trim().toUpperCase();
        if (!/^[A-Z0-9]{10}$/.test(asin)) {
          toast.error("Para programar se necesita un ASIN de Amazon válido (10 caracteres)");
          return;
        }
        const storeName = stores.find((store) => store.id === form.store_id)?.name ?? "Amazon";
        const scheduledPayload: ScheduledDealCreatePayload = {
          asin,
          title: payload.title,
          slug: payload.slug,
          description_web: payload.description ?? "",
          short_description: payload.short_description,
          telegram_text: form.telegram_text ?? "",
          offer_price: payload.current_price,
          regular_price: payload.previous_price,
          discount_percentage: payload.discount_percentage ?? 0,
          image_url: payload.image_url,
          images: payload.images,
          affiliate_url: payload.affiliate_url,
          store_name: storeName,
          store_id: payload.store_id,
          category_id: categorySelection.category_id,
          subcategory_id: payload.subcategory_id,
          brand: payload.brand,
          shipping_info: payload.shipping_info,
          expires_at: payload.expires_at,
          scheduled_at: new Date(form.scheduled_for).toISOString(),
          source: "manual",
          show_keepa_chart: payload.show_keepa_chart,
          deal_id: reuseDealId,
        };
        await scheduledDealsService.create(scheduledPayload);
        toast.success("Chollo programado");
        setCalendarRefresh((value) => value + 1);
      } else if (editing) {
        const update: DealUpdatePayload = { ...payload };
        await dealsService.update(editing.id, update);
        toast.success("Chollo actualizado");
      } else if (reuseDealId) {
        // Autorrelleno de un ASIN en borrador o «Sin oferta»: mismo registro.
        await dealsService.update(reuseDealId, payload);
        toast.success("Chollo actualizado");
      } else {
        await dealsService.create({ ...payload, source: "manual" });
        toast.success("Chollo creado");
      }
      setReuseDealId(null);
      setShowForm(false);
      load();
    } catch (e: unknown) {
      // El backend devuelve 409 DUPLICATE_DEAL cuando otro chollo ya tiene
      // este external_id (ASIN). Para CREATE abrimos el diálogo con las
      // opciones de sobrescribir / ir a editar / cancelar.
      // Para UPDATE mostramos un toast normal: el admin ya está editando un
      // deal concreto y el conflicto es raro (sólo si cambia el ASIN).
      if (!editing && isDuplicateDealError(e)) {
        setDuplicateConflict({
          existing_deal: e.data.existing_deal,
          pendingPayload: payload,
        });
        return;
      }
      toast.error(errorMessage(e));
    }
  };

  /** "Sobrescribir el existente": aplica los datos del form actual sobre el
   *  deal que ya tiene ese ASIN. Conserva id, slug, comentarios, votos y
   *  favoritos del registro original. */
  const overwriteExisting = async () => {
    if (!duplicateConflict?.pendingPayload) return;
    try {
      await dealsService.update(
        duplicateConflict.existing_deal.id,
        duplicateConflict.pendingPayload,
      );
      toast.success("Chollo sobrescrito");
      setDuplicateConflict(null);
      setShowForm(false);
      load();
    } catch (e: unknown) {
      toast.error(errorMessage(e));
    }
  };

  /** "Ir al chollo existente": navega a la página pública del chollo, que
   *  ya muestra un botón EDITAR para admins desde donde acceder al form
   *  con todos los datos cargados. Mejor UX que saltar directo al admin:
   *  el admin ve primero cómo está publicado y decide si entrar a editar. */
  const goEditExisting = () => {
    if (!duplicateConflict) return;
    const slug = duplicateConflict.existing_deal.slug;
    setDuplicateConflict(null);
    setShowForm(false);
    nav({ to: "/chollo/$slug", params: { slug } });
  };

  /** Chollo ya programado: abre su programación en el calendario. */
  const openExistingSchedule = () => {
    if (!duplicateConflict) return;
    setCalendarDealId(duplicateConflict.existing_deal.id);
    setDuplicateConflict(null);
  };

  /** Chollo ya publicado: vuelve a buscar el enlace reaprovechando ese chollo
   *  y sigue el flujo normal de programación con los datos nuevos. */
  const scheduleExistingAgain = () => {
    const url = duplicateConflict?.url;
    setDuplicateConflict(null);
    if (url) void autofillFromAmazon(url, { reuseExisting: true });
  };

  return (
    <div>
      <TelegramHandoffPanel handoff={telegram} onSchedule={scheduleFromTelegram} />
      <div className="flex items-center justify-between mb-4 flex-wrap gap-3">
        <h2 className="font-mono text-sm uppercase text-cyan-glow">Gestión de chollos</h2>
        <div className="flex items-center gap-2">
          <button
            onClick={startNew}
            className="bg-cyan-glow text-surface-900 font-mono text-xs font-bold px-4 py-2 flex items-center gap-2 hover:bg-foreground"
          >
            <Plus className="size-4" /> NUEVO
          </button>
        </div>
      </div>

      <AmazonAutofillPanel
        url={amazonUrl}
        busy={autofilling}
        provider={aiProvider}
        onUrlChange={setAmazonUrl}
        onProviderChange={handleAiProviderChange}
        onAutofill={autofill}
        onLinkOnly={linkOnly}
      />

      {importResult && importResult.status !== "use_amazon_flow" && (
        <AffiliateImportPanel
          result={importResult}
          conflicts={importConflicts}
          ready={!!readiness?.applies && readiness.ready}
          busy={autofilling}
          onChooseProgram={(programId) => retryImport({ program_id: programId })}
          onChooseCandidate={(productKey) => retryImport({ product_key: productKey })}
          onSearchIds={(ids) => retryImport({ ...ids, product_key: null })}
          onResolveConflict={(conflict) => {
            setForm((f) => resolveConflict(f, conflict));
            setImportConflicts((list) => list.filter((c) => c.field !== conflict.field));
          }}
          onOpenExisting={openExistingDeal}
          onDismiss={() => {
            setImportResult(null);
            setImportConflicts([]);
          }}
        />
      )}

      <ScheduledDealsCalendar
        refreshToken={calendarRefresh}
        stores={stores}
        cats={cats}
        subcats={subcats}
        openDealId={calendarDealId}
        onOpenHandled={handleCalendarOpen}
        onChanged={handleCalendarChanged}
      />

      <div ref={formRef} className="scroll-mt-4" />
      {showForm && (
        <DealFormPanel
          form={form}
          setForm={setForm}
          isEditing={!!editing}
          telegramSection={
            editing ? (
              <DealTelegramDraftSection
                dealId={editing.id}
                value={form.telegram_post}
                onChange={(telegram_post) => setForm((f) => ({ ...f, telegram_post }))}
                buildRequest={telegramRequestFromForm}
                provider={aiProvider}
                onProviderChange={handleAiProviderChange}
              />
            ) : undefined
          }
          stores={stores}
          cats={cats}
          subcats={subcats}
          images={images}
          onSubmit={save}
          onCancel={() => setShowForm(false)}
          onOpenTelegram={openTelegramPanelFromForm}
          networkSection={
            networkForm ? (
              <NetworkDealSection form={form} setForm={setForm} onReadiness={setReadiness} />
            ) : undefined
          }
          telegramDisabledReason={
            !networkForm
              ? null
              : !editing
                ? "Guarda primero el chollo (borrador) para poder publicarlo en Telegram."
                : !readiness?.ready
                  ? "No cumple aún las reglas de publicación (ver la lista de arriba)."
                  : null
          }
        />
      )}

      <AdminDealsFilters
        search={search}
        onSearch={setSearch}
        status={statusFilter}
        onStatus={setStatusFilter}
        counts={counts}
        shown={deals.length}
        loading={loading}
      />
      <AdminDealsTable
        deals={deals}
        onEdit={startEdit}
        onTelegram={openTelegramPanelFromDeal}
        onRemove={remove}
      />
      {hasMore && (
        <div className="mt-3 flex justify-center">
          <button
            type="button"
            onClick={loadMore}
            disabled={loading}
            className="border border-surface-700 px-4 py-2 font-mono text-xs uppercase hover:border-cyan-glow hover:text-cyan-glow disabled:opacity-50"
          >
            {loading ? "Cargando…" : "Cargar más"}
          </button>
        </div>
      )}

      <DuplicateDealDialog
        open={!!duplicateConflict}
        existing={duplicateConflict?.existing_deal}
        busy={autofilling}
        onClose={() => setDuplicateConflict(null)}
        onGoExisting={goEditExisting}
        onOverwrite={duplicateConflict?.pendingPayload ? overwriteExisting : undefined}
        onOpenSchedule={openExistingSchedule}
        onScheduleAgain={duplicateConflict?.url ? scheduleExistingAgain : undefined}
      />
    </div>
  );
}
