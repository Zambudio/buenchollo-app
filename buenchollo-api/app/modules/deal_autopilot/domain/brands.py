"""Marcas admitidas por el publicador automático.

Lista de fábrica: las que el dueño ya publicaba, sin las genéricas o
desconocidas que se habían colado, más las reconocidas de cada categoría que
faltaban. Un asterisco marca las destacadas (puntúan más). Se edita desde el
panel, sin tocar código; lo guardado allí sustituye a esta lista."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

DEFAULT_BRANDS: tuple[str, ...] = tuple(
    line.strip()
    for block in (
        # Audio
        "Sony*, Bose*, JBL*, Sennheiser*, Beats*, Bowers & Wilkins*, Marshall*, Apple*, Samsung*, Edifier, Soundcore, "
        "Anker*, Jabra*, Technics*, Audio-Technica*, beyerdynamic*, AKG*, Philips, Denon*, Yamaha*, Harman Kardon*, "
        "Bang & Olufsen*, Klipsch*, Sonos*, Ultimate Ears*, Skullcandy, Nothing*, CMF, CMF BY NOTHING, Shokz*, SoundPEATS, 1MORE, Creative, "
        "Marley, JVC, Panasonic, Pioneer DJ, Hercules, Numark, PreSonus, Shure*, RØDE*, Blue, Elgato*, HyperX*, "
        "Focal*, Final Audio, EPOS*, Vieta Pro, Energy Sistem, ULTIMEA, Pioneer, Onkyo, Polk Audio*, Fender, Tribit",
        # Periféricos y gaming
        "Logitech*, Logitech G*, Razer*, Corsair*, SteelSeries*, ASUS*, ROG*, MSI*, Trust, GXTrust, Trust Gaming, "
        "Keychron*, Cherry*, Glorious*, Redragon, Mars Gaming, The G-Lab, Epomaker, Akko, MonsGeek, YUNZII, Royal Kludge, RK ROYAL KLUDGE, Turtle Beach, "
        "Thrustmaster*, GameSir, 8BitDo*, PowerA, Power A, Nacon, Hori, Nintendo*, PlayStation*, Xbox*, Microsoft*, "
        "SCUF*, Backbone*, Electronic Arts, Square Enix, Ubisoft, SEGA, Capcom, Bandai Namco, Bandai, Warner Bros, "
        "Warner Bros. Games, Konami, Bethesda, Activision, 2K Games, Rockstar Games*, Fanatec*, Wacom*, XP-PEN, HUION, "
        "OBSBOT*, Insta360*, Newskill, Nox, NOX XTREME PRODUCTS, Rapoo, Atari, Meta*, Meta Quest*, Valve*, Secretlab*, Noblechairs*, Lian Li*",
        # Informática y componentes
        "HP*, Lenovo*, Dell*, Alienware*, Acer*, LG*, AOC*, BenQ*, ViewSonic*, iiyama, Gigabyte*, Gigabyte Technology*, "
        "AORUS*, HUAWEI*, Xiaomi*, Honor*, GMKtec, GEEKOM, Beelink, MINISFORUM, Intel*, AMD*, NVIDIA*, ASRock, "
        "Seasonic*, be quiet!*, Cooler Master*, NZXT*, Fractal Design*, Thermalright, Thermaltake, ARCTIC*, Noctua*, "
        "DeepCool, Antec, Phanteks, EVGA*, Zotac, PNY, Sapphire*, PowerColor, Palit, Gainward, INNO3D, "
        "Canon*, Epson*, Brother*, KODAK, HKC, KTC, INNOCN, JapanNext, Creality*, Bambu Lab*, Elegoo",
        # Almacenamiento y redes
        "Western Digital*, WD*, WD_BLACK*, Seagate*, SanDisk*, Kingston*, Crucial*, Lexar, Toshiba, KIOXIA, "
        "SK hynix*, ADATA, XPG, TeamGroup, Patriot, Verbatim, Synology*, QNAP*, TERRAMASTER, UGREEN, ORICO, "
        "TP-Link*, Tapo, Kasa, AVM*, FRITZ!*, NETGEAR*, eero*, Google*, Linksys, D-Link, Tenda, Cudy, MERCUSYS, GL.iNet, "
        "Ubiquiti*, MikroTik*, devolo*, Eaton, APC*, Salicru",
        # Móviles, tabletas, carga y relojes
        "Motorola*, OPPO*, OnePlus*, realme*, POCO*, Redmi*, vivo, ZTE, Nokia, TCL, Belkin*, Baseus, INIU, CUKTECH, "
        "Spigen*, ESR, Mophie*, Garmin*, Amazfit*, Fitbit*, Polar*, Suunto*, COROS*, Withings*, Mobvoi, Ticwatch, HUAWEI WATCH*",
        # Televisión, foto y casa
        "Hisense*, Sharp, Toshiba TV, Amazon*, Echo*, Ring*, Blink*, Roku*, NVIDIA SHIELD*, XGIMI*, Nebula*, "
        "Epson Home*, DJI*, GoPro*, Nikon*, Fujifilm*, Olympus*, OM SYSTEM*, SIGMA*, Tamron*, Manfrotto*, NEEWER, "
        "Reolink, EZVIZ, Imou, eufy*, eufy Security*, Arlo*, Netatmo*, SwitchBot, Aqara*, Shelly*, SONOFF, meross, "
        "Philips Hue*, Hue*, Nanoleaf*, Govee, WiZ, Bosch*, SIEMENS*, Balay, AEG*, Electrolux*, Whirlpool, Candy, "
        "Haier, Beko, Miele*, roborock*, dreame*, ECOVACS*, iRobot*, Roomba*, Dyson*, Shark*, Ninja*, Cosori*, "
        "Instant Pot*, De'Longhi*, KRUPS*, Philips*, Nespresso*, Dolce Gusto, SMEG*, KitchenAid*, Moulinex, Tefal*, "
        "Rowenta, Cecotec, Taurus, Severin, Braun*, Oral-B*, Kärcher*, EcoFlow*, EF ECOFLOW*, BLUETTI*, Jackery*, "
        "Duracell, Energizer, Varta, Brennenstuhl, Divoom, Plaud, XREAL*, VITURE*, Lamicall, Nulea, Samsonite*, Targus, "
        "Kensington*",
    )
    for line in block.split(",")
)


def brand_key(name: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", name.replace("Ø", "O").replace("ø", "o"))
                    if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", plain.lower())


@dataclass(frozen=True)
class BrandList:
    """Marcas admitidas (`allowed`) y, entre ellas, las destacadas (`top`)."""

    allowed: frozenset[str]
    top: frozenset[str]

    @classmethod
    def parse(cls, lines: Iterable[str]) -> "BrandList":
        allowed, top = set(), set()
        for line in lines:
            key = brand_key(line)
            if key:
                allowed.add(key)
                if line.strip().endswith("*"):
                    top.add(key)
        return cls(frozenset(allowed), frozenset(top))

    def accepts(self, brand: str) -> bool:
        return brand_key(brand) in self.allowed

    def is_top(self, brand: str) -> bool:
        return brand_key(brand) in self.top


def clean_brand_lines(lines: Iterable[str]) -> list[str]:
    """Lista del panel sin vacíos ni repetidas, en orden alfabético."""
    unique: dict[str, str] = {}
    for line in lines:
        name = re.sub(r"\s+", " ", line).strip()
        if brand_key(name):
            unique.setdefault(brand_key(name), name)
    return sorted(unique.values(), key=str.lower)
