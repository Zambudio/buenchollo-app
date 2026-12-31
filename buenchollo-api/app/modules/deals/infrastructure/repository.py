from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import all_, case, exists, false, func, or_, select, text
from sqlalchemy.orm import defer, selectinload, undefer
from sqlalchemy.dialects.postgresql import array, insert as pg_insert
from app.modules.deals.domain.models import Deal, DealVote, Favorite
from app.modules.deals.domain.text_search import term_patterns

# Lo que ve el público en el buscador: ofertas vigentes y fichas «Sin oferta».
_VISIBLE = ("active", "expired")


def _matches_text(search: str, corrections: dict[str, list[str]] | None = None):
    patterns = term_patterns(search, corrections)
    return Deal.search_text.op("~")(all_(array(patterns))) if patterns else false()


class DealRepository:
    """Repository for managing deals in the database."""
    def __init__(self, session: AsyncSession):
        self.session = session

    def savepoint(self):
        return self.session.begin_nested()

    @staticmethod
    def _base_deal_query():
        """Select(Deal) con las relaciones que casi todo endpoint necesita precargadas
        (category, subcategory, store, author). Centraliza el selectinload para evitar
        repetirlo en cada query."""
        return select(Deal).options(
            selectinload(Deal.category),
            selectinload(Deal.subcategory),
            selectinload(Deal.store),
            selectinload(Deal.author),
            undefer(Deal.listing_availability),
        )

    @classmethod
    def _card_query(cls):
        """Para listados de tarjetas: sin los textos largos, que la tarjeta no enseña y
        gastan transferencia de Supabase (ADR-028). Solo para leer; leerlos después falla."""
        return cls._base_deal_query().options(
            defer(Deal.description, raiseload=True),
            defer(Deal.telegram_text, raiseload=True),
            defer(Deal.import_snapshot, raiseload=True),
        )

    async def get_by_id(self, deal_id: str, *, for_update: bool = False) -> Deal | None:
        """`for_update` bloquea la fila hasta el fin de la transacción
        (SELECT ... FOR UPDATE): serializa operaciones sobre el mismo chollo."""
        query = self._base_deal_query().where(Deal.id == deal_id)
        if for_update:
            query = query.with_for_update(of=Deal)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def reload(self, deal_id: str) -> Deal | None:
        """Como `get_by_id` pero refrescando un deal que ya está en la sesión:
        sin `populate_existing`, sus relaciones (p. ej. `author` tras cambiar
        `created_by`) seguirían con los valores cargados antes."""
        result = await self.session.execute(
            self._base_deal_query()
            .where(Deal.id == deal_id)
            .execution_options(populate_existing=True)
        )
        return result.scalars().first()

    async def get_by_slug(self, slug: str) -> Deal | None:
        result = await self.session.execute(
            self._base_deal_query().where(Deal.slug == slug)
        )
        return result.scalars().first()

    async def find_by_external_id(
        self, external_id: str, *, exclude_id: str | None = None
    ) -> Deal | None:
        """Busca un deal por su `external_id` (ASIN en el caso de Amazon).

        `exclude_id` permite ignorar el propio deal al validar duplicados
        en un UPDATE (no auto-colisión).
        """
        stmt = select(Deal).where(Deal.external_id == external_id)
        if exclude_id:
            stmt = stmt.where(Deal.id != exclude_id)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_latest_active(self, limit: int = 10) -> list[Deal]:
        result = await self.session.execute(
            self._card_query()
            .where(Deal.status == "active")
            .order_by(Deal.published_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def count_active_since(self, since) -> int:
        """Chollos activos publicados (o reactivados) después de `since`: el
        contador de «novedades desde tu última visita»."""
        result = await self.session.execute(
            select(func.count()).select_from(Deal).where(Deal.status == "active", Deal.published_at > since)
        )
        return int(result.scalar() or 0)

    async def get_top_discount_active_since(self, since, limit: int = 10, offset: int = 0) -> list[Deal]:
        """Los activos publicados por primera vez desde `since` con más
        descuento: el ranking «chollos de la semana». Un chollo antiguo que se
        reactiva (vuelve a estar en oferta) no cuenta como de la semana, ni el que
        terminó por fecha y ha vuelto solo a la web: el ranking sale en Telegram."""
        result = await self.session.execute(
            self._base_deal_query()
            .where(
                Deal.status == "active", Deal.first_published_at >= since, Deal.current_price > 0,
                Deal.web_only_since.is_(None),
                # Puede haber caducado y seguir activo hasta el siguiente paso del limpiador.
                or_(Deal.expires_at.is_(None), Deal.expires_at > func.now()),
            )
            .order_by(
                # El mismo descuento que muestra el resumen: el guardado o, si
                # falta, el calculado con el precio anterior.
                func.coalesce(
                    Deal.discount_percentage,
                    func.round(100 * (1 - Deal.current_price / func.nullif(Deal.previous_price, 0))),
                )
                .desc()
                .nullslast(),
                Deal.published_at.desc(),
                Deal.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def get_popular_active(self, limit: int = 10) -> list[Deal]:
        result = await self.session.execute(
            self._card_query()
            .where(Deal.status == "active")
            .order_by(Deal.temperature.desc(), Deal.published_at.desc(), Deal.id.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    @staticmethod
    def _apply_active_filters(
        query,
        category_id: str | None = None,
        subcategory_id: str | None = None,
        store_id: str | None = None,
        search: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        min_discount: int | None = None,
        include_expired: bool = False,
        corrections: dict[str, list[str]] | None = None,
    ):
        """`include_expired`: también las fichas «Sin oferta», que siguen
        publicadas. Nunca con descuento mínimo: un chollo sin oferta no tiene
        descuento vigente."""
        search = (search or "").strip()
        if include_expired and min_discount is None:
            query = query.where(Deal.status.in_(_VISIBLE))
        else:
            query = query.where(Deal.status == "active")
        if category_id:
            query = query.where(Deal.category_id == category_id)
        if subcategory_id:
            query = query.where(Deal.subcategory_id == subcategory_id)
        if store_id:
            query = query.where(Deal.store_id == store_id)
        if search:
            query = query.where(_matches_text(search, corrections))
        if min_price is not None:
            query = query.where(Deal.current_price >= min_price)
        if max_price is not None:
            query = query.where(Deal.current_price <= max_price)
        if min_discount is not None:
            query = query.where(Deal.discount_percentage >= min_discount)
        return query

    async def count_active(
        self,
        category_id: str | None = None,
        subcategory_id: str | None = None,
        store_id: str | None = None,
        search: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        min_discount: int | None = None,
        include_expired: bool = False,
        corrections: dict[str, list[str]] | None = None,
    ) -> int:
        query = self._apply_active_filters(
            select(func.count(Deal.id)),
            category_id=category_id,
            subcategory_id=subcategory_id,
            store_id=store_id,
            search=search,
            min_price=min_price,
            max_price=max_price,
            min_discount=min_discount,
            include_expired=include_expired,
            corrections=corrections,
        )
        result = await self.session.execute(query)
        return int(result.scalar_one())

    async def text_exists(self, search: str, corrections: dict[str, list[str]] | None = None) -> bool:
        """Si alguna ficha visible coincide con el texto, sin más filtros."""
        query = select(exists().where(Deal.status.in_(_VISIBLE), _matches_text(search, corrections)))
        return bool((await self.session.execute(query)).scalar_one())

    async def visible_words(self, min_length: int, max_length: int) -> set[str]:
        """Palabras de solo letras de las fichas visibles, para corregir erratas."""
        words = (
            select(func.unnest(func.string_to_array(Deal.search_text, " ")).label("word"))
            .where(Deal.status.in_(_VISIBLE))
            .subquery()
        )
        query = (
            select(words.c.word)
            .distinct()
            .where(words.c.word.op("~")("^[a-z]+$"), func.length(words.c.word).between(min_length, max_length))
        )
        return set((await self.session.execute(query)).scalars().all())

    async def search_active(
        self,
        category_id: str | None = None,
        subcategory_id: str | None = None,
        store_id: str | None = None,
        search: str | None = None,
        min_price: float | None = None,
        max_price: float | None = None,
        min_discount: int | None = None,
        sort: str = "recent",
        limit: int = 20,
        offset: int = 0,
        include_expired: bool = False,
        corrections: dict[str, list[str]] | None = None,
    ) -> list[Deal]:
        query = self._apply_active_filters(
            self._card_query(),
            category_id=category_id,
            subcategory_id=subcategory_id,
            store_id=store_id,
            search=search,
            min_price=min_price,
            max_price=max_price,
            min_discount=min_discount,
            include_expired=include_expired,
            corrections=corrections,
        )

        # Cada orden incluye desempates estables. Sin ellos, PostgreSQL puede
        # devolver en distinto orden dos filas con la misma temperatura (muy
        # habitual con 0 votos), haciendo que se repitan o salten entre paginas.
        order_by = {
            "recent": (Deal.published_at.desc(), Deal.id.desc()),
            "popular": (Deal.temperature.desc(), Deal.published_at.desc(), Deal.id.desc()),
            "discount": (
                Deal.discount_percentage.desc().nullslast(),
                Deal.published_at.desc(),
                Deal.id.desc(),
            ),
            "price_asc": (Deal.current_price.asc(), Deal.published_at.desc(), Deal.id.desc()),
        }[sort]
        if include_expired:
            # Las ofertas vigentes siempre delante de las fichas «Sin oferta».
            if sort == "discount":
                # Sin oferta no hay descuento por el que ordenar: por fecha.
                order_by = (
                    case((Deal.status == "active", Deal.discount_percentage)).desc().nullslast(), *order_by[1:]
                )
            order_by = ((Deal.status != "active").asc(), *order_by)
        query = query.order_by(*order_by).offset(offset).limit(limit)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    @staticmethod
    def _admin_search(query, q: str | None):
        """Filtro de texto del listado admin: título o marca, sin distinguir mayúsculas."""
        term = (q or "").strip()
        if not term:
            return query
        return query.where(
            Deal.title.icontains(term, autoescape=True)
            | Deal.brand.icontains(term, autoescape=True)
        )

    async def get_all_admin(
        self,
        status: str | None = None,
        limit: int = 200,
        offset: int = 0,
        q: str | None = None,
    ) -> list[Deal]:
        query = self._admin_search(self._base_deal_query(), q)
        if status and status != "all":
            query = query.where(Deal.status == status)
        query = query.order_by(Deal.created_at.desc(), Deal.id.desc()).offset(offset).limit(limit)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def count_admin_by_status(self, q: str | None = None) -> dict[str, int]:
        """Recuento por estado (con el mismo filtro de texto) para las pestañas del admin."""
        query = self._admin_search(select(Deal.status, func.count()).select_from(Deal), q)
        rows = (await self.session.execute(query.group_by(Deal.status))).all()
        counts = {status: int(n) for status, n in rows}
        return {"all": sum(counts.values()), **counts}

    async def create(self, deal: Deal) -> Deal:
        self.session.add(deal)
        await self.session.flush()
        return deal

    async def update(self, deal: Deal) -> Deal:
        # Ya que la sesión trackea el objeto, no hace falta hacer session.add o update explícito si fue modificado.
        # Pero flush() nos asegura los cambios.
        await self.session.flush()
        return deal

    async def delete(self, deal: Deal) -> None:
        await self.session.delete(deal)
        await self.session.flush()

    # --- Votos ---

    async def get_user_vote(self, deal_id: str, user_id: str) -> int | None:
        result = await self.session.execute(
            select(DealVote.vote).where(DealVote.deal_id == deal_id, DealVote.user_id == user_id)
        )
        return result.scalar()

    async def get_user_votes_bulk(self, deal_ids: list[str], user_id: str) -> dict[str, int]:
        """Votos del usuario para un lote de chollos (p.ej. los de una grid),
        en una sola query en vez de una petición por tarjeta."""
        if not deal_ids:
            return {}
        result = await self.session.execute(
            select(DealVote.deal_id, DealVote.vote).where(
                DealVote.deal_id.in_(deal_ids), DealVote.user_id == user_id
            )
        )
        return {str(deal_id): vote for deal_id, vote in result.all()}

    async def upsert_vote(self, deal_id: str, user_id: str, vote: int) -> None:
        stmt = pg_insert(DealVote).values(
            deal_id=deal_id, user_id=user_id, vote=vote
        ).on_conflict_do_update(
            index_elements=["deal_id", "user_id"],
            set_={"vote": vote}
        )
        await self.session.execute(stmt)
        await self.session.flush()

    async def delete_vote(self, deal_id: str, user_id: str) -> None:
        result = await self.session.execute(
            select(DealVote).where(DealVote.deal_id == deal_id, DealVote.user_id == user_id)
        )
        vote_obj = result.scalars().first()
        if vote_obj:
            await self.session.delete(vote_obj)
            await self.session.flush()

    async def recalculate_votes(self, deal_id: str) -> dict:
        """Recalcula votes_up, votes_down y temperature desde deal_votes y actualiza el deal."""
        row = (await self.session.execute(
            text("""
                UPDATE deals SET
                    votes_up    = (SELECT COUNT(*) FROM deal_votes WHERE deal_id = CAST(:id AS uuid) AND vote = 1),
                    votes_down  = (SELECT COUNT(*) FROM deal_votes WHERE deal_id = CAST(:id AS uuid) AND vote = -1),
                    temperature = (SELECT COALESCE(SUM(vote), 0) FROM deal_votes WHERE deal_id = CAST(:id AS uuid))
                WHERE id = CAST(:id AS uuid)
                RETURNING temperature, votes_up, votes_down
            """),
            {"id": deal_id},
        )).mappings().first()
        return dict(row) if row else {"temperature": 0, "votes_up": 0, "votes_down": 0}

    async def get_many_by_ids(self, deal_ids: list[str]) -> list[Deal]:
        """Resuelve varios deals por id en una sola query (p.ej. bloques de
        producto recomendado del blog referenciando chollos existentes)."""
        if not deal_ids:
            return []
        result = await self.session.execute(
            self._base_deal_query().where(Deal.id.in_(deal_ids))
        )
        return list(result.scalars().all())

    async def get_visible_by_ids(self, deal_ids: list[str]) -> list[Deal]:
        """Los que el público puede ver, en el orden de `deal_ids`."""
        deals = {deal.id: deal for deal in await self.get_many_by_ids(deal_ids) if deal.status in _VISIBLE}
        return [deals[deal_id] for deal_id in deal_ids if deal_id in deals]

    async def get_sitemap_entries(self, limit: int = 5000) -> list:
        """URLs públicas permanentes (catálogo permanente): ofertas activas y
        chollos sin oferta. Solo las columnas que necesita el sitemap."""
        result = await self.session.execute(
            select(
                Deal.slug,
                Deal.status,
                Deal.updated_at,
                Deal.published_at,
                Deal.title,
                Deal.image_url,
                Deal.category_id,
                Deal.subcategory_id,
            )
            .where(Deal.status.in_(("active", "expired")))
            .order_by(Deal.published_at.desc())
            .limit(limit)
        )
        return list(result.all())

    async def user_has_profile(self, user_id: str) -> bool:
        """Comprueba si existe un perfil en la tabla profiles para el user_id dado."""
        result = await self.session.execute(
            text("SELECT 1 FROM profiles WHERE user_id::text = :uid LIMIT 1"),
            {"uid": user_id},
        )
        return result.scalar() is not None

    async def increment_click_count(self, deal_id: str) -> int | None:
        """Incrementa atómicamente click_count y devuelve el nuevo valor.
        Devuelve None si el deal no existe."""
        row = (
            await self.session.execute(
                text(
                    "UPDATE deals SET click_count = COALESCE(click_count, 0) + 1 "
                    "WHERE id = CAST(:id AS uuid) RETURNING click_count"
                ),
                {"id": deal_id},
            )
        ).first()
        await self.session.flush()
        return row[0] if row else None

    # --- Favoritos ---

    async def get_favorites(self, user_id: str) -> list[Deal]:
        result = await self.session.execute(
            self._card_query()
            .join(Favorite, Favorite.deal_id == Deal.id)
            .where(Favorite.user_id == user_id)
            .order_by(Favorite.created_at.desc())
        )
        return list(result.scalars().all())

    async def is_favorite(self, deal_id: str, user_id: str) -> bool:
        result = await self.session.execute(
            select(Favorite.id).where(Favorite.deal_id == deal_id, Favorite.user_id == user_id)
        )
        return result.scalar() is not None

    async def add_favorite(self, deal_id: str, user_id: str) -> None:
        # Un doble clic llega como dos peticiones a la vez: la segunda no hace nada.
        await self.session.execute(
            pg_insert(Favorite)
            .values(deal_id=deal_id, user_id=user_id)
            .on_conflict_do_nothing(index_elements=["deal_id", "user_id"])
        )

    async def remove_favorite(self, deal_id: str, user_id: str) -> None:
        result = await self.session.execute(
            select(Favorite).where(Favorite.deal_id == deal_id, Favorite.user_id == user_id)
        )
        fav = result.scalars().first()
        if fav:
            await self.session.delete(fav)
            await self.session.flush()
