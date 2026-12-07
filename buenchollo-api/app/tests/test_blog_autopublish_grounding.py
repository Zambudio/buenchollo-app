"""Comprobación de datos de las secciones escritas por la IA, con fallos
reales vistos en los artículos de diciembre de 2026."""

from app.modules.blog_autopublish.domain.grounding import (
    ground_section,
    grounded_text,
    is_grounded,
    keep_supported,
    section_claims,
    talks_about_listing,
)

FELLOWES_12MS = [
    "Fellowes Powershred 12MS",
    "puede triturar hasta 12 hojas A4 a la vez en mini partículas de 4x12mm (DIN P-4)",
    "puede triturar de forma continua durante 30 minutos antes de requerir un período de enfriamiento de 10 minutos",
    "una espaciosa papelera extraíble de 23 litros con una práctica ventana de visualización",
]
LX85 = ["Fellowes LX85", "Tritura hasta 12 hojas en partículas de 4 x 40 mm, nivel P-4"]
SONY = [
    "Sony WH-CH720N Auriculares Inalámbricos Diadema con Noise Cancelling",
    "DISEÑO LIGERO: Con solo 192 g, los WH-CH720N son los auriculares inalámbricos con Noise Cancelling más ligeros de Sony",
    "AUDIO DE ALTA CALIDAD: puedes usar el ecualizador de 5 bandas en la app Sony | Sound Connect",
]
CRUCIAL = [
    "Crucial X9 SSD 1TB Portátil, hasta 1050MB/s, Compatible con PC, Mac, PlayStation y Xbox",
    "Con una sencilla conexión USB-C, la SSD portátil Crucial X9 es la solución de almacenamiento compatible",
]
AMAZFIT = ["pantalla AMOLED ultra brillante de 1,5\" y 3,000 nits", "Hasta 25 días de autonomía"]
ANKER = ["𝟐𝟎,𝟎𝟎𝟎 𝐦𝐀𝐡 de potencia portátil: pesa solo 360 g", "Se han sometido para soportar más de 10,000 flexiones"]


def test_cifra_cambiada_respecto_a_la_ficha():
    # gpt-5-nano cambió el corte de la LX85 (4 × 40 mm) por el de la 12Ms.
    assert not is_grounded("Corta en partículas de 4 × 12 mm, más finas que la media.", LX85)
    assert is_grounded("Corta en partículas de 4 × 40 mm con nivel P-4.", LX85)
    assert is_grounded("Tritura 12 hojas en partículas de 4x12 mm (DIN P-4).", FELLOWES_12MS)


def test_cifras_que_no_estan_en_la_ficha():
    assert not is_grounded("Su peso de 192 g y la promesa de hasta 35 horas de batería.", SONY)
    assert not is_grounded("Una conexión USB-C 3.2 para PC y Mac.", CRUCIAL)
    assert not is_grounded("Diseñada para 1-3 usuarios.", FELLOWES_12MS)


def test_misma_cifra_con_otro_formato():
    assert is_grounded("Pantalla AMOLED de 1,5 pulgadas y 3.000 nits.", AMAZFIT)
    assert is_grounded("Con 20.000 mAh pesa 360 g y aguanta más de 10.000 flexiones.", ANKER)
    assert is_grounded("Ecualizador de 5 bandas y solo **192 g**.", SONY)


def test_frases_sobre_la_ficha():
    assert talks_about_listing("La ficha no indica la velocidad de escritura.")
    assert talks_about_listing("No se especifica la potencia por puerto individual.")
    assert talks_about_listing("No indica con certeza si puede cargar portátiles grandes.")
    assert not talks_about_listing("Sin resistencia al agua declarada, mejor no llevarlos a entrenar.")


def test_se_quitan_solo_las_frases_sin_respaldo():
    text = (
        "Con solo **192 g** son los más ligeros de Sony. "
        "Además prometen hasta 35 horas de batería. Y se nota en el cuello."
    )
    assert grounded_text(text, SONY) == "Con solo **192 g** son los más ligeros de Sony. Y se nota en el cuello."


def test_seccion_con_solo_datos_comprobados():
    data = {
        "name": "Fellowes Powershred 12Ms",
        "paragraphs": [
            "Tritura 12 hojas en partículas de 4x12 mm. Diseñada para 1-3 usuarios.",
            "La ficha no detalla el nivel de ruido.",
        ],
        "pros": ["Ciclo de 30 minutos.", "Papelera de 25 litros."],
        "cons": ["Enfría 10 minutos tras cada ciclo.", "La ficha no indica el ruido."],
    }
    assert ground_section(data, FELLOWES_12MS) == {
        "name": "Fellowes Powershred 12Ms",
        "paragraphs": ["Tritura 12 hojas en partículas de 4x12 mm."],
        "pros": ["Ciclo de 30 minutos."],
        "cons": ["Enfría 10 minutos tras cada ciclo."],
    }


def test_sin_ventajas_comprobadas_no_hay_seccion():
    data = {"paragraphs": ["Tritura 12 hojas."], "pros": ["Aguanta 35 horas."], "cons": []}
    assert ground_section(data, FELLOWES_12MS) is None


def test_veredicto_por_afirmacion():
    data = {
        "name": "Fellowes Powershred 12Ms",
        "paragraphs": ["Tritura 12 hojas en partículas de 4x12 mm. Necesita pausas largas entre tandas."],
        "pros": ["Retroceso automático contra atascos.", "Es más silenciosa que la media."],
        "cons": ["Enfría 10 minutos tras 30 de uso."],
    }
    assert section_claims(data) == [
        "Tritura 12 hojas en partículas de 4x12 mm.",
        "Necesita pausas largas entre tandas.",
        "Retroceso automático contra atascos.",
        "Es más silenciosa que la media.",
        "Enfría 10 minutos tras 30 de uso.",
    ]
    assert keep_supported(data, [True, False, True, False, True]) == {
        "name": "Fellowes Powershred 12Ms",
        "paragraphs": ["Tritura 12 hojas en partículas de 4x12 mm."],
        "pros": ["Retroceso automático contra atascos."],
        "cons": ["Enfría 10 minutos tras 30 de uso."],
    }
