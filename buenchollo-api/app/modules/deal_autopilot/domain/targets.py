"""Qué se busca en Amazon: tipos de producto llamativos de las categorías que el
dueño publica, repartidos como su selección de los últimos 60 días.

`appeal` ordena por lo interesante que es el tipo de producto (−8 a +10).
`accessory`: la búsqueda es de accesorios útiles de marca (cargadores, hubs…);
en las demás, fundas, recambios y consumibles se descartan."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Target:
    key: str
    keywords: str
    index: str  # SearchIndex de amazon.es
    subcategory: str  # slug de la subcategoría de la web
    appeal: float = 0.0
    accessory: bool = False


ELECTRONICS, COMPUTERS, GAMES = "Electronics", "Computers", "VideoGames"
HOME, APPLIANCES = "HomeAndKitchen", "Appliances"

# En orden de rotación: cada ronda toma unas pocas seguidas, de familias distintas.
TARGETS: tuple[Target, ...] = (
    Target("auriculares-anc", "auriculares inalámbricos cancelación de ruido", ELECTRONICS, "auriculares-bluetooth", 8),
    Target("monitor-gaming", "monitor gaming", COMPUTERS, "monitores", 8),
    Target("teclado-mecanico", "teclado mecánico", COMPUTERS, "teclados", 5),
    Target("smartphone", "smartphone libre 5G", ELECTRONICS, "smartphones-list", 10),
    Target("altavoz-bluetooth", "altavoz bluetooth portátil", ELECTRONICS, "altavoces", 6),
    Target("mando", "mando inalámbrico consola PC", GAMES, "mandos", 5),
    Target("portatil", "ordenador portátil", COMPUTERS, "portatiles", 10),
    Target("raton-gaming", "ratón gaming inalámbrico", COMPUTERS, "ratones", 5),
    Target("tv", "smart TV 4K", ELECTRONICS, "smart-tv", 10),
    Target("smartwatch", "smartwatch GPS", ELECTRONICS, "smartwatches", 7),
    Target("ssd", "SSD NVMe M.2", COMPUTERS, "ssd-m2", 6),
    Target("router", "router WiFi 6", COMPUTERS, "routers", 3),
    Target("tablet", "tablet Android", COMPUTERS, "tablets", 9),
    Target("barra-sonido", "barra de sonido", ELECTRONICS, "barras-sonido", 7),
    Target("placa-base", "placa base AM5 LGA1700 LGA1851", COMPUTERS, "placas-base", 4),
    Target("robot-aspirador", "robot aspirador", HOME, "varios-hh4f", 8),
    Target("raton-ergonomico", "ratón inalámbrico ergonómico", COMPUTERS, "ratones", 2),
    Target("nintendo", "juego Nintendo Switch", GAMES, "nintendo", 4),
    Target("mini-pc", "mini PC", COMPUTERS, "mini-pc", 6),
    Target("auriculares-gaming", "auriculares gaming", COMPUTERS, "auriculares", 5),
    Target("cargador", "cargador USB C GaN", ELECTRONICS, "cargadores", 0, True),
    Target("camara-seguridad", "cámara de vigilancia WiFi", ELECTRONICS, "camaras-seguridad", 3),
    Target("webcam", "webcam", COMPUTERS, "webcams", 2),
    Target("cafetera", "cafetera superautomática espresso", HOME, "cafeteras-giby", 7),
    Target("monitor-4k", "monitor 4K QHD", COMPUTERS, "monitores", 7),
    Target("altavoz-wifi", "altavoz inteligente", ELECTRONICS, "echo", 5),
    Target("teclado-gaming", "teclado gaming", COMPUTERS, "teclados", 4),
    Target("powerbank", "batería externa power bank", ELECTRONICS, "powerbanks", 0, True),
    Target("fuente", "fuente de alimentación modular 80 Plus Gold", COMPUTERS, "fuentes-alimentacion", 3),
    Target("ps5", "juego PS5", GAMES, "playstation-5clr", 4),
    Target("auriculares-deporte", "auriculares deportivos bluetooth", ELECTRONICS, "auriculares-bluetooth", 5),
    Target("disco-externo", "disco duro externo SSD portátil", COMPUTERS, "ssd", 5),
    Target("camara", "cámara instantánea compacta mirrorless", ELECTRONICS, "camaras", 7),
    Target("iluminacion", "iluminación inteligente", HOME, "smart-home", 2),
    Target("impresora", "impresora multifunción", COMPUTERS, "impresoras", 3),
    Target("altavoces-pc", "altavoces PC estantería", ELECTRONICS, "altavoces", 4),
    Target("mesh", "sistema WiFi Mesh", COMPUTERS, "wifi-mesh", 4),
    Target("refrigeracion", "refrigeración líquida CPU", COMPUTERS, "refrigeracion", 3),
    Target("freidora", "freidora de aire", HOME, "freidoras-de-aire-h5ul", 6),
    Target("microfono", "micrófono USB streaming", ELECTRONICS, "microfonos", 3),
    Target("docking", "docking station USB C hub", COMPUTERS, "docking", 0, True),
    Target("smartphone-gama-alta", "móvil Samsung Galaxy Xiaomi Pixel Motorola", ELECTRONICS, "smartphones-list", 10),
    Target("camara-accion", "cámara de acción", ELECTRONICS, "camaras-deportivas", 7),
    Target("volante", "volante joystick simulador", GAMES, "joysticks", 5),
    Target("microsd", "tarjeta microSD", COMPUTERS, "tarjetas-sd", 0, True),
    Target("pack-teclado", "teclado y ratón inalámbrico combo", COMPUTERS, "packs-teclado-raton", 2),
    Target("nas", "servidor NAS", COMPUTERS, "nas", 5),
    Target("aspirador", "aspirador sin cable", HOME, "varios-hh4f", 6),
)
BY_KEY = {target.key: target for target in TARGETS}


def next_batch(cursor: int, size: int) -> tuple[list[Target], int]:
    """Las siguientes búsquedas de la rotación y el cursor para la próxima ronda."""
    size = min(size, len(TARGETS))
    batch = [TARGETS[(cursor + i) % len(TARGETS)] for i in range(size)]
    return batch, (cursor + size) % len(TARGETS)
