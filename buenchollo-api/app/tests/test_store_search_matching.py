"""Coincidencia prudente de modelo, con títulos reales de Amazon y Coolmod."""

import re
from decimal import Decimal

import pytest

from app.core.text import normalize
from app.modules.store_search.domain.matching import (
    Article,
    is_console,
    is_generic,
    is_main_product,
    main_product_pattern,
    matching_articles,
    names_console,
    relaxations,
    wants_console,
    words_of,
)

IPHONE = Article('Apple iPhone 16 6.1" 8GB 128GB 5G Blanco EU', "Apple", "Smartphones")
S25 = Article('Samsung Galaxy S25 6.2" 12GB 512GB 5G Gris', "Samsung", "Smartphones")


def _found(query: str, *articles: Article, correct: bool = False) -> list[Article]:
    return matching_articles(query, articles, *(relaxations(query, words_of(articles)) if correct else ()))


@pytest.mark.parametrize(("query", "article"), [
    ("iphone 16", IPHONE),
    ("iphone 16 128gb", IPHONE),
    ("iphone 16 128 GB", IPHONE),
    ("samsung s25", S25),
    ("galaxy s25 512gb", S25),
    ("rtx 5070 ti", Article("Gigabyte GeForce RTX 5070 Ti Gaming OC 16GB GDDR7 DLSS4", "Gigabyte", "Tarjetas Gráficas")),
    ("rtx5070", Article("MSI GeForce RTX 5070 VENTUS OC 12GB GDDR7 DLSS4", "COOLMOD", "Tarjetas Gráficas")),
    ("sony wh-1000xm5", Article("Sony WH-1000XM5 Inalámbricos Con Noise Cancelling Azules", "Sony", "Auriculares")),
    ("sony wh 1000 xm5", Article("Sony WH-1000XM5 Inalámbricos Con Noise Cancelling Azules", "Sony", "Auriculares")),
    ("samsung 990 pro 1tb", Article("Samsung 990 PRO 1TB PCIe x4 NVMe", "Samsung", "Almacenamiento HDD y SSD")),
    ("monitor 27", Article('AOC Profesional Q27P3CW 27" QHD IPS 100Hz 4 ms GtG', "AOC", "Monitores")),
    ("odyssey s32dg702", Article('Samsung Odyssey G7 S32DG702EU 32" UHD 4K', "Samsung", "Monitores")),
    ("airpods", Article("Apple Airpods Max 2 Gen Naranja", "Apple", "Auriculares")),
    ("airpods 4", Article("Apple AirPods 4 Con Estuche De Carga Blanco", "Apple", "Auriculares")),
    ("portatil rtx 5070", Article('Acer Predator Helios Neo 16 AI U9-275HX RTX 5070 32GB 1TB 16"', "Acer", "Portátiles")),
    ("msi katana 17", Article('MSI Katana 17 HX B14WGK i7-14650HX RTX 5070 32GB 1TB 17.3"', "MSI", "Portátiles")),
    ("funda galaxy s4", Article("Samsung Galaxy S4 Con Tapa Naranja - Funda Móvil", "Samsung", "Fundas y Protectores de Pantalla")),
    ("cable hdmi", Article("Cable HDMI 2.1 8K 2m", "Aisens", "Cables Vídeo")),
    ("samsung 990 pro 1tb", Article("Samsung 990 PRO M.2 1000 GB PCI Express 4.0 V-NAND MLC NVMe", "Samsung")),
    ("samsung 990 pro 1000gb", Article("Samsung 990 PRO 1TB PCIe x4 NVMe", "Samsung")),
    ("galaxy s25 256gb", Article("Samsung Galaxy S25 5G, 12/256GB, Silver Shadow - Unlocked", "Samsung")),
    ("portatil rtx 5070", Article("Lenovo LOQ 15 - Ordenador Portátil 15.6 FHD, i7, 16GB, RTX 5070", "Lenovo")),
    ("ps5", Article("Sony PlayStation 5 Slim 1TB", "Sony", "Playstation 5")),
    ("playstation 5", Article("God of War Ragnarok PS5", "Sony", "Playstation 5")),
    ("ps5 pro", Article("Sony PlayStation 5 Pro", "Sony", "Playstation 5")),
    ("ddr5 32gb 6000", Article("Corsair Vengeance DDR5 6000MHz 32GB 2x16GB CL30", "Corsair", "Memorias RAM")),
    ("ddr5 6000mhz", Article("Corsair Vengeance DDR5 6000 MHz 32GB", "Corsair", "Memorias RAM")),
    ("cargador iphone 15", Article("Cargador iPhone 15 20W USB-C", "Genérico", "")),
    ("anker 737", Article("Cargador Anker 737 120W", "Anker", "")),
    # La potencia o la capacidad ya dicen que se busca un cargador o una batería.
    ("gan 65w", Article("Cargador GaN 65W USB-C 3 Puertos", "Genérico", "")),
    ("65w usb c", Article("Cargador USB-C 65W", "Genérico", "")),
    ("power bank 20000mah", Article("Batería Externa 20000mAh, Power Bank", "Genérico", "")),
    ("powerbank 20000 mah", Article("Batería Externa 20000 mAh Powerbank", "Genérico", "")),
    ("ipad", Article("Apple iPad 11 128GB", "Apple", "Tablets")),
    # Con la categoría en forma de ruta manda el último tramo: aquí Carrefour tiene las gráficas.
    ("rtx 5070", Article("Gigabyte Geforce Rtx 5070 Eagle", "Gigabyte", "Informática > Accesorios Informática > Componentes")),
    ("televisor samsung 55", Article('TV 55" OLED S95H 4K', "Samsung", "Productos > TV/Audio > Televisores")),
    ("logitech", Article("Logitech K480 Teclado para PC, Tablet y Móvil", "Logitech", "")),
])
def test_encuentra_lo_que_se_busca(query, article):
    assert _found(query, article) == [article]


@pytest.mark.parametrize(("query", "article"), [
    # Otro modelo
    ("iphone 16", Article('Apple iPhone 16 Pro Max 6.9" 8GB 512GB 5G', "Apple", "Smartphones")),
    ("iphone 16 pro", Article('Apple iPhone 16 Pro Max 6.9" 8GB 512GB 5G', "Apple", "Smartphones")),
    ("iphone 17", Article('Apple iPhone 17e 6.1" 8GB 256GB 5G Rosa Palo', "Apple", "Smartphones")),
    ("galaxy s25", Article('Samsung Galaxy S25 Edge 6.7" 12GB 256GB 5G', "Samsung", "Smartphones")),
    ("galaxy s25", Article('Samsung Galaxy S25+ 6.7" 12GB 256GB', "Samsung", "Smartphones")),
    ("rtx 5070", Article("INNO3D GeForce RTX 5070 Ti X3 16GB GDDR7", "Inno3d", "Tarjetas Gráficas")),
    ("rtx 5070", Article("Gigabyte RTX5070Ti Eagle", "Gigabyte", "Tarjetas Gráficas")),
    ("ryzen 7 7800x", Article("AMD Ryzen 7 7800X3D 4.2 GHz", "AMD", "Procesadores")),
    ("intel 14700", Article("Intel Core i7-14700KF", "Intel", "Procesadores")),
    ("sony wh-1000xm5", Article("Sony WH-1000XM6 Auriculares inalámbricos", "Sony", "")),
    ("sony wh-1000xm5", Article(
        "Sony ULT Wear Auriculares inalambricos Bluetooth con cancelación de Ruido | Auriculares de diadema, "
        "ULT POWER SOUND, Deep bass, WH-1000XM5 procesador, 30 Horas de batería - Gris", "Sony")),
    ("mx master 3", Article("Logitech MX Master 3S 8000 Dpi", "Logitech", "Ratones")),
    # Otra capacidad
    ("galaxy s25 256gb", S25),
    ("samsung 990 pro 1tb", Article("Samsung 990 PRO 2TB PCIe x4 NVMe", "Samsung", "Almacenamiento HDD y SSD")),
    ("ssd 1tb", Article('Western Digital Blue 1TB 3.5" SATA3 64MB', "Western Digital", "Almacenamiento HDD y SSD")),
    # La categoría de Samsung junta tres modelos
    ("galaxy s26 fe", Article(
        "Samsung Galaxy S26 - Negro, Negro (256 GB)", "Samsung", "Home > Mobile > Smartphones > Galaxy S26 | S26+ | S26 FE")),
    ("galaxy watch8", Article(
        "Samsung Galaxy Watch8 | Watch8 Classic Sport Band", "Samsung", "Clothing & Accessories > Watches > Accesorios")),
    # Fundas, accesorios y cosas «para» lo que se busca
    ("galaxy s25", Article("Nevox Samsung Galaxy S25 Con Tapa Negro", "Nevox", "Fundas y Protectores de Pantalla")),
    ("iphone 16", Article("Funda para iPhone 16 transparente", "Spigen", "")),
    ("iphone 16", Article("Cargador rápido 20W para iPhone 16", "Anker", "")),
    ("galaxy s25", Article("Samsung Cargador rápido para Galaxy S25", "Samsung", "")),
    ("iphone 16", Article("Cristal templado compatible con iPhone 16", "ESR", "")),
    ("iphone 15", Article("Spigen Ultra Hybrid iPhone 15", "Spigen", "")),
    ("iphone 15", Article("Cargador iPhone 15 20W", "Genérico", "")),
    ("iphone 15", Article("Batería iPhone 15 3349mAh", "Genérico", "")),
    ("galaxy s24 4000mah", Article("Batería Galaxy S24 4000mAh", "Genérico", "")),
    ("portatil 65w", Article("Cargador Portátil 65W", "Genérico", "")),
    ("xiaomi 5000mah", Article("Batería Xiaomi BN5A 5000mAh recambio", "OEM", "Recambios")),
    ("xiaomi 5000mah", Article("Cargador Xiaomi 5000mAh", "Genérico", "")),
    ("lenovo thinkpad 65w", Article("Cargador Lenovo ThinkPad 65W", "Genérico", "")),
    ("iphone 15", Article("Caja vacía iPhone 15", "Apple", "")),
    ("ps5", Article("Sony PlayStation 5 Pro", "Sony", "Playstation 5")),
    ("ipad", Article("DeepCool Socket LGA 1700 AS500", "DeepCool", "Disipadores y Kits All In One")),
    ("ps5", Article("Krom Kanji Para PC/Mac/Nintendo Switch/PS4/PS5/Android Negro", "Krom", "Auriculares")),
    ("portatil hp", Article('HP Everyday Odyssey Funda Hasta 16" Gris', "HP", "Accesorios Portátiles")),
    # Equipos que solo llevan dentro el componente
    ("rtx 5070", Article("COOLPC Gamer XII - Ryzen 7 7800X3D / GeForce RTX 5070 12Gb", "COOLPC", "COOLPC Gaming Extreme")),
    ("asus rtx 5070", Article("Asus ROG G700 G700TF Ultra 7 265KF RTX 5070 32GB", "Asus", "P Cs Sobremesa")),
    ("rtx 5070", Article("Lenovo Legion 5 - Ordenador Portátil Gaming 15\" RTX 5070", "Lenovo", "")),
])
def test_descarta_lo_que_no_es(query, article):
    assert _found(query, article) == []


SONY = Article("Sony WH-CH520 Auriculares inalámbricos", "Sony", "")


def test_corrige_erratas_con_las_palabras_de_los_propios_resultados():
    assert _found("auricualres sony", SONY, correct=True) == [SONY]
    assert _found("auricualres sony", SONY) == []


def test_una_palabra_generica_que_nadie_usa_no_vacia_los_resultados():
    phone = Article("Samsung Galaxy S24 Smartphone 256GB", "Samsung", "")
    assert _found("movil samsung s24", phone, correct=True) == [phone]
    # Pero si alguno la usa, filtra.
    mobile = Article("Samsung Galaxy S24 móvil libre", "Samsung", "")
    assert _found("movil samsung s24", phone, mobile, correct=True) == [mobile]


def test_una_palabra_no_generica_siempre_cuenta():
    assert _found("airpods pro", Article("Samsung Galaxy Buds 3 Pro", "Samsung", ""), correct=True) == []


@pytest.mark.parametrize(("title", "price", "expected"), [
    ("Nintendo Switch 2", "590.95", True),
    ("Nintendo Switch 2 + Mario Kart World", "604.95", True),
    ("Consola Sony PlayStation 5 Slim", "499", True),
    ("Sony PlayStation 5 Slim + Mando DualSense", "549", True),
    ("Nintendo Switch 2 Mario Kart World", "89.95", False),
    ("Sony PS5 DualSense Edge V2 Blanco", "211.96", False),  # catálogo real de Coolmod
    ("Sandisk microSDXC 1TB Con Licencia Nintendo", "374.95", False),
    ("Switch TP-Link 24 puertos", "199", False),
])
def test_que_es_una_consola(title, price, expected):
    assert is_console(title, Decimal(price)) is expected


@pytest.mark.parametrize("query", [
    "ps5", "ps 5", "PS5 Pro", "ps5 slim 1tb", "playstation 5", "consola ps5", "ps5 consola", "sony ps5 slim digital",
    "ps5 slim blanca", "ps5 con lector", "nintendo switch", "nintendo switch 2", "nintendo switch oled", "switch 2",
    "ps5 standard", "ps5 slim estandar", "switch lite", "xbox", "xbox series x", "xbox series s 512gb", "steam deck", "steam deck oled 1tb",
])
def test_buscar_solo_la_consola(query):
    assert names_console(query) and wants_console(query)


@pytest.mark.parametrize("query", [
    "god of war ps5", "ps5 god of war", "mando ps5", "mario kart 8 switch", "mario kart nintendo switch 2",
    "juegos switch 2", "mando xbox", "funda steam deck", "switch", "switch 24 puertos", "switch 8", "iphone 15",
])
def test_buscar_algo_para_la_consola_no_es_buscar_la_consola(query):
    assert not names_console(query) and not wants_console(query)


@pytest.mark.parametrize("query", ["consola", "consolas", "playstation", "nintendo", "consola sony"])
def test_con_la_marca_o_consola_a_secas_la_consola_sigue_delante(query):
    assert wants_console(query)


@pytest.mark.parametrize(("query", "generic"), [
    ("lavadora", True), ("macbook air", True), ("portátil", True), ("mochila portatil", True),
    ("rtx 5070", False), ("galaxy s25 ultra", False), ("lavadora 8 kg", False),  # exactas: como siempre
    ("funda ipad", False), ("soporte monitor", False), ("cable hdmi", False), ("bateria portatil", False),
])
def test_solo_las_busquedas_genericas_adelantan_el_producto(query, generic):
    assert is_generic(query) is generic


# Casos reales de Carrefour (marketplace: la categoría la elige cada vendedor) y de Coolmod.
@pytest.mark.parametrize(("query", "title", "brand", "category", "marketplace", "main"), [
    ("lavadora", "Lavadora Balay 3TS993BP, 9 kg", "Balay", "Electrodomésticos > Lavadoras", True, True),
    ("lavadora", "Aro Interior Puerta Lavadora Balay Bosch 362253", "Balay", "Electrodomésticos > Recambios", True, False),
    ("lavadora", "Arandela Plana 3403-18 Lennie Zincada", "Lennie", "Electrodomésticos > Lavadoras", True, False),
    ("lavadora", "Bosch Goma Escotilla Lavadora", "Bosch", "Electrodomésticos > Recambios", True, False),
    ("portatil", "Ordenador Portátil Acer Chromebook 314", "Acer", "Informática > Portátiles", True, True),
    ("portatil", "Mochila Portatil 15,6 Con Usb", "Sevilla", "Informática > Maletines Mochilas PC", True, False),
    ("portatil", "Pantalla Portátil Led Ltn140at21", "", "Informática > Componentes y Cables PC", True, False),
    ("portatil", "Acer Vero Obp 15.6 Maletín Gris", "Acer", "Informática > Portátiles", True, False),
    ("portatil", "Asus Vivobook 15 X1504MA", "Asus", "Portátiles", False, True),
    ("ipad", "Apple iPad, 11'' Liquid Retina, Chip A16", "Apple", "iPad Tablet eBook > iPad Tablet", True, True),
    ("ipad", "Huion Hs64 Se - Tableta Gráfica", "Huion", "iPad Tablet eBook > iPad Tablet", True, False),
    ("macbook air", "Portatil Apple Macbook Air (2020), M1", "Apple", "Informática > Portátiles", True, True),
    ("macbook air", "Macbook Air 2022 M2 T-slot Ledge Lock Adaptador", "", "Informática > Ordenadores", True, False),
    ("macbook air", "Batería Apple Macbook Air 11 A1465", "Apple", "Informática > Componentes", True, False),
    ("lapiz ipad", "Lápiz Óptico Para iPad", "Asus", "Accesorios iPad", True, True),
    ("raton", "Logitech B100 Blanco", "Logitech", "Ratones", False, True),
    ("disco duro", "Seagate Expansion 2TB USB 3.0", "Seagate", "Discos Duros Externos", False, True),
    ("raton", "Cherry Stream Desktop", "Cherry", "Combos Teclado Ratón", False, False),
    # Solo la marca: todo lo suyo, por precio, y antes que lo que solo la nombra.
    ("balay", "Balay 3TS993BP", "Balay", "Lavadoras", True, True),
    ("corsair", "Corsair Cable USB-C", "Corsair", "Cables", False, True),
    ("corsair", "COOLPC Gamer Corsair", "COOLPC", "COOLPC Gaming", False, False),
    ("balay", "Lavadora Balay 3TS993BP", "Balay", "Lavadoras", True, True),
    ("fractal", "Fractal Design Pop Air", "Fractal Design", "Cajas", False, True),
    # Vendedores que se llaman como un producto.
    ("portatil", "Teclado Portátil Lenovo Edge E11", "PORTATIL MOVIL", "Portátiles", True, False),
    ("portatil", "Batería Dell Latitude 6430u Portatil", "PORTATILMOVIL", "Portátiles", True, False),
    ("portatil", "Portátil Lenovo Thinkpad T480", "PORTATIL MOVIL", "Portátiles", True, True),
    # «TV», «Smart TV» y «Televisor» son lo mismo.
    ("televisor", 'TV 43" Neo QLED QN73H 4K Samsung', "Samsung", "TV & Home Cinema", False, True),
    ("televisor", "Smart Tv 32 Pulgadas Bsl-32t2sv", "Bsl", "Televisores TV", True, True),
    ("televisor samsung", 'Samsung TV 24" Full HD F6005', "Samsung", "TV & Home Cinema", False, True),
    ("smart tv", 'Televisor Daewoo 55" Smart TV', "Daewoo", "Televisores TV", True, True),
    ("televisor", "Mando Para Tv Samsung", "", "Televisores TV", True, False),
])
def test_el_producto_y_no_su_recambio(query, title, brand, category, marketplace, main):
    article = Article(title, brand, category)
    trust = not marketplace
    assert is_main_product(query, article, trust_category=trust) is main
    if main:  # la preselección de la base de datos no puede dejarlo fuera
        text = normalize(f"{title} {brand} {category}")
        assert re.search(main_product_pattern(query, trust_category=trust), text)
