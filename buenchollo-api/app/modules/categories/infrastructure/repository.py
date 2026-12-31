from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import or_, select, text, update
from app.modules.categories.domain.covers import CoverState
from app.modules.categories.domain.models import Category
from app.modules.categories.domain.overview import CategoryRow, CategoryStats, OverviewDeal

# Chollos activos atribuidos a su categoría y a su subcategoría: cada chollo
# cuenta en las dos (la principal suma los de todas sus subcategorías).
_ACTIVE_BY_CATEGORY = """
    WITH d AS (
        SELECT d.category_id, d.subcategory_id, d.title, d.slug, d.image_url,
               d.current_price, d.previous_price, d.discount_percentage, d.price_reference_type,
               d.published_at, s.name AS store_name
        FROM deals d
        LEFT JOIN stores s ON s.id = d.store_id
        WHERE d.status = 'active'
    )
    SELECT category_id AS cid, d.* FROM d WHERE category_id IS NOT NULL
    UNION ALL
    SELECT subcategory_id AS cid, d.* FROM d
    WHERE subcategory_id IS NOT NULL AND subcategory_id IS DISTINCT FROM category_id
"""

# Foto del último chollo publicado (activo o «Sin oferta»), por categoría.
_LATEST_IMAGE_BY_CATEGORY = """
    WITH d AS (
        SELECT category_id AS cid, image_url, published_at FROM deals
        WHERE category_id IS NOT NULL AND status IN ('active', 'expired')
          AND image_url IS NOT NULL AND image_url <> ''
        UNION ALL
        SELECT subcategory_id, image_url, published_at FROM deals
        WHERE subcategory_id IS NOT NULL AND status IN ('active', 'expired')
          AND image_url IS NOT NULL AND image_url <> ''
    )
    SELECT DISTINCT ON (cid) cid, image_url FROM d ORDER BY cid, published_at DESC NULLS LAST
"""


def _float(value) -> float | None:
    return float(value) if value is not None else None

class CategoryRepository:
    """Repository for managing categories in the database."""
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_all_active(self) -> list[Category]:
        result = await self.session.execute(
            select(Category).where(Category.is_active == True).order_by(Category.display_order)
        )
        return list(result.scalars().all())

    async def get_with_active_deals(self) -> list[Category]:
        """Solo categorías raíz activas que tienen al menos un deal activo."""
        result = await self.session.execute(
            select(Category)
            .where(
                Category.is_active == True,
                Category.parent_id.is_(None),
                text(
                    "EXISTS ("
                    "  SELECT 1 FROM deals"
                    "  WHERE deals.status = 'active'"
                    "  AND deals.category_id = categories.id"
                    ")"
                ),
            )
            .order_by(Category.display_order)
        )
        return list(result.scalars().all())

    async def overview_rows(self) -> list[CategoryRow]:
        result = await self.session.execute(
            select(Category)
            .where(Category.is_active == True)
            .order_by(Category.display_order, Category.name)
        )
        return [
            CategoryRow(
                id=c.id,
                name=c.name,
                slug=c.slug,
                parent_id=c.parent_id,
                display_order=c.display_order or 0,
                description=c.description,
                cover_image_url=c.cover_image_url,
                cover_source=c.cover_source,
                icon=c.icon,
            )
            for c in result.scalars().all()
        ]

    async def active_stats(self) -> dict[str, CategoryStats]:
        rows = await self.session.execute(
            text(
                "SELECT cid, count(*) AS total, count(*) FILTER (WHERE status = 'active') AS n, "
                "max(discount_percentage) FILTER (WHERE status = 'active') AS mx FROM ("
                "  SELECT category_id AS cid, status, discount_percentage FROM deals"
                "  WHERE category_id IS NOT NULL AND status IN ('active', 'expired')"
                "  UNION ALL"
                "  SELECT subcategory_id, status, discount_percentage FROM deals"
                "  WHERE subcategory_id IS NOT NULL AND subcategory_id IS DISTINCT FROM category_id"
                "  AND status IN ('active', 'expired')"
                ") x GROUP BY cid"
            )
        )
        return {
            str(row.cid): CategoryStats(int(row.n), int(row.mx) if row.mx is not None else None, int(row.total))
            for row in rows
        }

    async def top_active_deals(self, per_category: int) -> list[OverviewDeal]:
        """Los `per_category` chollos activos con más descuento de cada categoría."""
        rows = await self.session.execute(
            text(
                f"""
                SELECT * FROM (
                    SELECT x.*, row_number() OVER (
                        PARTITION BY cid
                        ORDER BY discount_percentage DESC NULLS LAST, published_at DESC NULLS LAST, slug
                    ) AS rn
                    FROM ({_ACTIVE_BY_CATEGORY}) x
                ) ranked
                WHERE rn <= :n
                ORDER BY cid, rn
                """
            ),
            {"n": per_category},
        )
        return [
            OverviewDeal(
                category_id=str(row.cid),
                title=row.title,
                slug=row.slug,
                image_url=row.image_url or None,
                current_price=_float(row.current_price),
                previous_price=_float(row.previous_price),
                discount_percentage=row.discount_percentage,
                store_name=row.store_name,
                price_reference_type=row.price_reference_type,
            )
            for row in rows
        ]

    async def best_active_images(self) -> dict[str, str]:
        """Foto del chollo activo con más descuento de cada categoría."""
        rows = await self.session.execute(
            text(
                f"""
                SELECT DISTINCT ON (cid) cid, image_url
                FROM ({_ACTIVE_BY_CATEGORY}) x
                WHERE image_url IS NOT NULL AND image_url <> ''
                ORDER BY cid, discount_percentage DESC NULLS LAST, published_at DESC NULLS LAST
                """
            )
        )
        return {str(row.cid): row.image_url for row in rows}

    async def latest_deal_images(self) -> dict[str, str]:
        rows = await self.session.execute(text(_LATEST_IMAGE_BY_CATEGORY))
        return {str(row.cid): row.image_url for row in rows}

    async def cover_states(self) -> list[CoverState]:
        categories = (await self.session.execute(select(Category))).scalars().all()
        names = {c.id: c.name for c in categories}
        return [
            CoverState(
                id=c.id,
                slug=c.slug,
                name=c.name,
                parent_name=names.get(c.parent_id) if c.parent_id else None,
                cover_image_url=c.cover_image_url,
                cover_source=c.cover_source,
            )
            for c in categories
        ]

    async def set_cover(self, category_id: str, image_url: str | None, source: str | None) -> None:
        await self.session.execute(
            update(Category)
            .where(Category.id == category_id)
            .values(
                cover_image_url=image_url,
                cover_source=source,
                cover_updated_at=datetime.now(timezone.utc),
            )
        )

    async def set_auto_cover(self, category_id: str, image_url: str, source: str) -> bool:
        """Portada elegida por el refresco. Nunca pisa una manual: el refresco
        lee los estados al empezar y, mientras busca en Amazon (segundos), el
        administrador puede fijar una a mano. Devuelve si se guardó."""
        result = await self.session.execute(
            update(Category)
            .where(
                Category.id == category_id,
                or_(Category.cover_source.is_(None), Category.cover_source != "manual"),
            )
            .values(
                cover_image_url=image_url,
                cover_source=source,
                cover_updated_at=datetime.now(timezone.utc),
            )
            .execution_options(synchronize_session=False)
        )
        return result.rowcount > 0

    async def get_by_id(self, category_id: str) -> Category | None:
        result = await self.session.execute(select(Category).where(Category.id == category_id))
        return result.scalars().first()

    async def get_by_slug(self, slug: str) -> Category | None:
        result = await self.session.execute(select(Category).where(Category.slug == slug))
        return result.scalars().first()

    async def get_all_admin(self) -> list[Category]:
        result = await self.session.execute(select(Category).order_by(Category.display_order))
        return list(result.scalars().all())

    async def create(self, category: Category) -> Category:
        self.session.add(category)
        await self.session.flush()
        return category

    async def delete(self, category: Category) -> None:
        await self.session.delete(category)
        await self.session.flush()
