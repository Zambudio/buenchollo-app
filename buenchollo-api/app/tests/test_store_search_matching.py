"""Coincidencia prudente de modelo, con títulos reales de Amazon y Coolmod."""

import pytest

from app.modules.store_search.domain.matching import Article, matching_articles, relaxations, words_of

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
    # Fundas, accesorios y cosas «para» lo que se busca
    ("galaxy s25", Article("Nevox Samsung Galaxy S25 Con Tapa Negro", "Nevox", "Fundas y Protectores de Pantalla")),
    ("iphone 16", Article("Funda para iPhone 16 transparente", "Spigen", "")),
    ("iphone 16", Article("Cargador rápido 20W para iPhone 16", "Anker", "")),
    ("galaxy s25", Article("Samsung Cargador rápido para Galaxy S25", "Samsung", "")),
    ("iphone 16", Article("Cristal templado compatible con iPhone 16", "ESR", "")),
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
