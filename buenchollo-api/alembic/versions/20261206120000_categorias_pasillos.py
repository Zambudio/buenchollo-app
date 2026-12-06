"""Rediseño de categorías («Pasillos»): fuera los tops comunitarios, portada e intro por categoría.

1. Elimina `product_top_votes` (votos de los tops por categoría, ADR-018). La
   funcionalidad se retira entera; ANTES de desplegar, backup de la tabla:
   `pg_dump --data-only -t public.product_top_votes > product_top_votes.sql`.
   El downgrade recrea la tabla vacía.
2. `categories.cover_image_url` / `cover_source` / `cover_updated_at`: foto
   persistente de cada categoría y subcategoría. `cover_source` dice de dónde
   sale: `deal` (foto de un chollo), `amazon` (imagen representativa buscada
   en Amazon y subida a Storage) o `manual` (fijada en el panel; el refresco
   automático no la toca). Backfill: el chollo activo con más descuento y, si
   no hay, el último chollo publicado (activo o «Sin oferta»).
3. `categories.description` pasa a ser la intro SEO visible y editable: se
   rellena solo donde está vacía, con un texto propio por slug.

Revision ID: 20261206120000
Revises: 20261203120000
"""

import sqlalchemy as sa
from alembic import op

revision = "20261206120000"
down_revision = "20261203120000"
branch_labels = None
depends_on = None

INTROS: dict[str, str] = {
    # Categorías principales (antes en `CATEGORY_INTROS` del frontend).
    "informatica": "Portátiles, monitores, mini PC y accesorios de oficina con descuento. Revisamos a diario el precio y el stock de cada oferta para que solo veas descuentos vigentes.",
    "componentes-pc": "Procesadores, tarjetas gráficas, placas base, memoria RAM y fuentes de alimentación en oferta. Ideal para montar o actualizar tu PC sin pagar de más.",
    "almacenamiento": "Discos SSD, discos duros, tarjetas de memoria y memorias USB rebajados. Fíjate en la capacidad real, la velocidad de lectura y la garantía del fabricante.",
    "perifericos": "Teclados, ratones, webcams, alfombrillas y accesorios para el escritorio con descuento, tanto para trabajar como para jugar.",
    "audio": "Auriculares inalámbricos, cascos con cancelación de ruido, barras de sonido y altavoces bluetooth en oferta, de marcas como Sony, JBL, Apple o Xiaomi.",
    "gaming-y-consolas": "Consolas, mandos, juegos y accesorios gaming con descuento. Revisamos el precio para avisarte cuando una rebaja es de verdad un chollo.",
    "smartphones-y-tablets": "Móviles, tablets y accesorios rebajados. Comprueba la versión (global o española), la memoria y las bandas de red antes de comprar.",
    "tv-e-imagen": "Televisores, proyectores y dispositivos de streaming en oferta. Compara tamaño, panel (OLED, QLED o LED) y frecuencia de refresco antes de decidir.",
    "fotografia-y-video": "Cámaras, objetivos, cámaras de acción, estabilizadores y drones con descuento para foto y vídeo.",
    "redes": "Routers wifi, sistemas mesh, repetidores, switches y adaptadores de red en oferta para mejorar la conexión de casa o de la oficina.",
    "domotica": "Enchufes inteligentes, bombillas, cámaras de seguridad, robots aspirador y asistentes de voz rebajados para automatizar tu casa.",
    "wearables": "Relojes inteligentes, pulseras de actividad y otros wearables con descuento. Fíjate en la autonomía y en la compatibilidad con tu móvil.",
    "energia": "Baterías externas, cargadores rápidos, cables y estaciones de energía portátiles en oferta.",
    "electrodomesticos-fzr7": "Cafeteras, freidoras de aire, lavadoras y pequeño electrodoméstico con descuento. Mira el consumo energético y el tamaño real antes de comprar.",
    "varios-xly2": "Chollos de tecnología que no encajan en otra categoría: gadgets, accesorios y curiosidades con un descuento comprobado.",
    # Subcategorías.
    "portatiles": "Portátiles en oferta para estudiar, trabajar o jugar. Compara procesador, RAM, tipo de pantalla y autonomía real antes de elegir.",
    "mini-pc": "Mini PC rebajados para oficina, centro multimedia o servidor doméstico. Mira el procesador, la RAM ampliable y las salidas de vídeo.",
    "monitores": "Monitores con descuento para oficina y gaming. Fíjate en la resolución, la tasa de refresco, el tipo de panel y si trae altura regulable.",
    "nas": "Servidores NAS en oferta para copias de seguridad y nube privada. Revisa el número de bahías, el procesador y si admite Docker.",
    "impresoras": "Impresoras de tinta, láser y multifunción rebajadas. Ten en cuenta el coste por página y el precio de los cartuchos o el tóner.",
    "procesadores": "Procesadores Intel y AMD en oferta. Comprueba el socket de tu placa base, el número de núcleos y si incluye disipador.",
    "placas-base": "Placas base con descuento para montar o actualizar tu PC. Revisa el socket, el chipset, el formato (ATX, mATX, ITX) y las ranuras M.2.",
    "fuentes-alimentacion": "Fuentes de alimentación rebajadas. Elige la potencia con margen para tu gráfica y busca certificación 80 Plus y cableado modular.",
    "cajas-pc": "Cajas de PC en oferta. Mira el formato de placa que admiten, la longitud máxima de gráfica y los ventiladores incluidos.",
    "refrigeracion": "Disipadores de aire y refrigeración líquida con descuento. Comprueba la compatibilidad con tu socket y la altura máxima de tu caja.",
    "ventiladores": "Ventiladores para caja de PC rebajados. Compara tamaño (120 o 140 mm), ruido en dB, conector PWM e iluminación.",
    "tarjeta-grafica-o5a5": "Tarjetas gráficas NVIDIA y AMD en oferta. Revisa la VRAM, el consumo, la longitud de la tarjeta y la fuente que necesitas.",
    "ssd": "Discos SSD SATA en oferta para dar vida a un PC o portátil antiguo. Mira la capacidad, la velocidad y los años de garantía.",
    "ssd-m2": "SSD M.2 NVMe rebajados. Comprueba si tu placa admite PCIe 4.0 o 5.0 y si el disco necesita disipador.",
    "hdd": "Discos duros mecánicos con descuento para almacenar mucho por poco. Fíjate en las RPM, la caché y si son aptos para NAS.",
    "tarjetas-sd": "Tarjetas SD y microSD en oferta. Para vídeo 4K busca clase V30 o superior; para consola o móvil, A2.",
    "carcasas-discos": "Carcasas y docks para discos duros y SSD rebajados. Revisa la conexión (USB-C, 10 Gbps) y el tamaño de disco que admiten.",
    "nas-7a7r": "Almacenamiento en red (NAS) con descuento para tener tus archivos y copias siempre a mano. Revisa bahías, discos compatibles y consumo.",
    "teclados": "Teclados mecánicos, de membrana e inalámbricos en oferta. Compara tipo de switch, distribución española y conexión.",
    "ratones": "Ratones gaming, ergonómicos e inalámbricos rebajados. Mira el sensor, el peso, los botones y la autonomía.",
    "packs-teclado-raton": "Packs de teclado y ratón con descuento para la oficina o el salón. Comprueba la distribución española y si comparten receptor.",
    "alfombrillas": "Alfombrillas de ratón en oferta, de tela, rígidas o XXL de escritorio. Fíjate en el tamaño y en la base antideslizante.",
    "webcams": "Webcams rebajadas para teletrabajo y streaming. Busca 1080p o 4K, buen micrófono y enfoque automático.",
    "hubs-usb": "Hubs USB y adaptadores USB-C con descuento. Revisa los puertos, la carga Power Delivery y la salida HDMI.",
    "docking": "Docks y estaciones de conexión en oferta para portátil. Comprueba la compatibilidad (Thunderbolt o USB-C), los monitores que admite y la potencia de carga.",
    "brazos-monitor": "Brazos y soportes de monitor rebajados. Mira el peso y el tamaño máximo, el anclaje VESA y si son de muelle de gas.",
    "auriculares": "Auriculares con cable y gaming en oferta. Fíjate en la conexión (jack, USB o inalámbrica), el micrófono y la comodidad para sesiones largas.",
    "auriculares-bluetooth": "Auriculares inalámbricos in-ear y de diadema rebajados. Compara cancelación de ruido, autonomía con estuche y códecs (AAC, LDAC) según tu móvil.",
    "altavoces": "Altavoces bluetooth portátiles, resistentes al agua y de sobremesa con descuento. Mira la potencia real (W RMS), la autonomía y si admite emparejar dos en estéreo.",
    "barras-sonido": "Barras de sonido para la tele en oferta. Revisa si traen subwoofer, conexión HDMI eARC y compatibilidad con Dolby Atmos.",
    "microfonos": "Micrófonos USB y XLR rebajados para streaming, pódcast y videollamadas. Mira el patrón polar y si incluye brazo o filtro antipop.",
    "dj": "Controladoras, mesas de mezclas y accesorios de DJ con descuento. Comprueba la compatibilidad con tu software (Rekordbox, Serato) y las entradas.",
    "nintendo": "Consolas, juegos y accesorios de Nintendo Switch y Switch 2 en oferta. Revisa la versión de la consola antes de comprar accesorios.",
    "consolas-portatiles": "Consolas portátiles y retro rebajadas. Compara pantalla, autonomía, almacenamiento y catálogo compatible.",
    "mandos": "Mandos para PC, consola y móvil en oferta. Mira la compatibilidad, la conexión (bluetooth o 2,4 GHz) y si traen sticks Hall.",
    "joysticks": "Joysticks, volantes y periféricos de simulación con descuento. Comprueba la compatibilidad con tu consola o PC y el anclaje.",
    "playstation-5clr": "Consolas, juegos y accesorios de PlayStation en oferta. Fíjate en si el accesorio es oficial y compatible con PS5.",
    "xbox-5ubj": "Consolas, mandos y accesorios de Xbox rebajados, también suscripciones Game Pass cuando hay promoción.",
    "sillas-escritorio-t7w5": "Sillas gaming y de escritorio con descuento. Revisa el soporte lumbar, los reposabrazos regulables y el peso máximo.",
    "smartphones-list": "Móviles libres rebajados. Comprueba la versión global o española, la memoria y las bandas 5G antes de comprar.",
    "tablets": "Tablets Android y iPad en oferta. Compara pantalla, procesador, almacenamiento y si admite lápiz o teclado.",
    "powerbanks": "Baterías externas con descuento. Mira la capacidad real, la carga rápida (PD) y si se pueden llevar en el avión.",
    "cargadores": "Cargadores rápidos USB-C y GaN rebajados. Revisa la potencia total, el número de puertos y la compatibilidad con tu móvil o portátil.",
    "cables-usb": "Cables USB-C, Lightning y de carga rápida en oferta. Fíjate en la potencia que soportan, la velocidad de datos y la longitud.",
    "accesorios-5rl7": "Fundas, protectores de pantalla, soportes y otros accesorios para móvil y tablet con descuento.",
    "televisores": "Televisores rebajados de todas las pulgadas. Compara panel, resolución, HDR y sistema operativo antes de decidir.",
    "smart-tv": "Smart TV en oferta con Google TV, Tizen o webOS. Mira la frecuencia de refresco, los puertos HDMI 2.1 y el brillo.",
    "tv-box": "TV Box y dispositivos de streaming con descuento para convertir cualquier tele en smart. Revisa la compatibilidad con 4K, HDR y las apps.",
    "capturadoras": "Capturadoras de vídeo rebajadas para hacer streaming o grabar consola. Fíjate en la resolución, los FPS y el passthrough.",
    "camaras": "Cámaras de fotos compactas, réflex y sin espejo en oferta. Compara sensor, objetivo incluido y vídeo 4K.",
    "camaras-deportivas": "Cámaras de acción y deportivas con descuento. Mira la estabilización, la resistencia al agua y la autonomía.",
    "gopro": "Cámaras GoPro y sus accesorios rebajados. Comprueba el modelo y la compatibilidad de baterías y soportes.",
    "drones": "Drones con cámara en oferta. Revisa el peso (normativa por encima de 250 g), la autonomía, el alcance y la estabilización.",
    "routers": "Routers wifi 6 y wifi 7 rebajados. Compara velocidad, cobertura, puertos 2,5 Gb y si admite red mesh.",
    "router-4g": "Routers 4G y 5G con descuento para segunda residencia o como respaldo. Comprueba las bandas compatibles con tu operador.",
    "repetidores-wifi": "Repetidores wifi en oferta para llevar la señal a toda la casa. Fíjate en el estándar wifi y en si tienen puerto Ethernet.",
    "wifi-mesh": "Sistemas wifi mesh rebajados para casas grandes o de varias plantas. Mira el número de nodos y el backhaul dedicado.",
    "switches": "Switches de red con descuento. Elige entre gestionables o no, velocidad (1 o 2,5 Gb) y número de puertos y PoE.",
    "plc": "Adaptadores PLC en oferta para llevar internet por la red eléctrica. Revisa la velocidad real y si incluyen wifi.",
    "sai": "SAI rebajados para proteger el PC, el NAS o el router de cortes de luz. Calcula la potencia en VA y la autonomía que necesitas.",
    "enchufes-inteligentes": "Enchufes inteligentes con descuento compatibles con Alexa y Google Home. Mira si miden consumo y si usan wifi, Zigbee o Matter.",
    "camaras-seguridad": "Cámaras de seguridad wifi en oferta para interior y exterior. Compara resolución, visión nocturna y almacenamiento local o en la nube.",
    "smart-home": "Bombillas, sensores, robots y aparatos para el hogar conectado rebajados. Comprueba el ecosistema compatible (Matter, Zigbee o wifi).",
    "echo": "Altavoces y pantallas Amazon Echo con descuento. Elige entre Echo Dot, Echo Show o Echo Pop según quieras pantalla o mejor sonido.",
    "smartwatches": "Relojes inteligentes en oferta. Compara autonomía, GPS, sensores de salud y compatibilidad con Android o iPhone.",
    "smart-rings": "Anillos inteligentes rebajados para medir sueño y actividad. Revisa la talla, la autonomía y si exigen suscripción.",
    "gafas-inteligentes": "Gafas inteligentes y de realidad virtual con descuento. Mira la compatibilidad, la autonomía y si admiten graduación.",
    "generadores-solares": "Estaciones de energía portátiles y paneles solares en oferta. Revisa la capacidad en Wh, la potencia de salida y los ciclos de batería.",
    "pilas": "Pilas y pilas recargables rebajadas. Para aparatos de mucho consumo, las recargables NiMH de baja autodescarga salen más a cuenta.",
    "cafeteras-giby": "Cafeteras superautomáticas, de cápsulas y de goteo con descuento. Compara presión, molinillo integrado y coste por taza.",
    "freidoras-de-aire-h5ul": "Freidoras de aire en oferta. Elige la capacidad según tu familia y mira si tienen doble cesta y ventana.",
    "frigorificos-gujo": "Frigoríficos y combis rebajados. Revisa la etiqueta energética, el No Frost y las medidas del hueco.",
    "lavadoras-gn4g": "Lavadoras con descuento. Compara capacidad en kilos, centrifugado, consumo y nivel de ruido.",
    "varios-hh4f": "Otros electrodomésticos en oferta: aspiradoras, planchas, batidoras y pequeño aparato para casa.",
    "accesorios-xtja": "Accesorios tecnológicos variados con descuento: fundas, soportes, organizadores y pequeños gadgets.",
    "varios-y175": "Chollos de tecnología variados que no encajan en otra categoría, con descuento comprobado.",
}


def upgrade() -> None:
    op.drop_table("product_top_votes")

    op.add_column("categories", sa.Column("cover_image_url", sa.Text(), nullable=True))
    op.add_column("categories", sa.Column("cover_source", sa.String(16), nullable=True))
    op.add_column("categories", sa.Column("cover_updated_at", sa.DateTime(timezone=True), nullable=True))

    op.execute(
        """
        WITH d AS (
            SELECT category_id AS cid, image_url, status, discount_percentage, published_at
            FROM deals
            WHERE category_id IS NOT NULL AND status IN ('active', 'expired')
              AND image_url IS NOT NULL AND image_url <> ''
            UNION ALL
            SELECT subcategory_id, image_url, status, discount_percentage, published_at
            FROM deals
            WHERE subcategory_id IS NOT NULL AND status IN ('active', 'expired')
              AND image_url IS NOT NULL AND image_url <> ''
        ), best AS (
            SELECT DISTINCT ON (cid) cid, image_url
            FROM d
            ORDER BY cid, (status = 'active') DESC,
                     CASE WHEN status = 'active' THEN discount_percentage END DESC NULLS LAST,
                     published_at DESC NULLS LAST
        )
        UPDATE categories AS c
        SET cover_image_url = best.image_url, cover_source = 'deal', cover_updated_at = now()
        FROM best
        WHERE best.cid = c.id
        """
    )

    intros = sa.table("categories", sa.column("slug", sa.String), sa.column("description", sa.String))
    for slug, text in INTROS.items():
        op.execute(
            intros.update()
            .where(intros.c.slug == slug)
            .where(sa.or_(intros.c.description.is_(None), sa.func.btrim(intros.c.description) == ""))
            .values(description=text)
        )


def downgrade() -> None:
    op.drop_column("categories", "cover_updated_at")
    op.drop_column("categories", "cover_source")
    op.drop_column("categories", "cover_image_url")
    # La intro sembrada se queda: `description` existía antes de esta migración.
    op.create_table(
        "product_top_votes",
        sa.Column("id", sa.UUID(as_uuid=False), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("product_id", sa.UUID(as_uuid=False), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "user_id",
            sa.UUID(as_uuid=False),
            sa.ForeignKey("profiles.user_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("product_id", "user_id", name="uq_product_top_votes_product_user"),
    )
    op.create_index("ix_product_top_votes_user_id", "product_top_votes", ["user_id"])
    op.execute("ALTER TABLE public.product_top_votes ENABLE ROW LEVEL SECURITY")
