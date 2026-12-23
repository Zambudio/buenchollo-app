"""Rehacer recortes publicados: qué fotos se eligen y cómo se cambian las URL."""

from app.modules.blog_autopublish.application.recut import product_photos, swap_urls
from app.modules.blog_autopublish.domain.editor_doc import image, product_card

OURS = "https://x.supabase.co/storage/v1/object/public/blog-images/autopublish/nas/ts233-1.webp"
MANUAL = "https://x.supabase.co/storage/v1/object/public/blog-images/ds224.webp"
LINK = "https://www.amazon.es/dp/B09MZBK7C8?tag=t-21"


def _doc():
    return {"type": "doc", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": OURS}]},
        image(OURS, "TS-233"),
        product_card("QNAP TS-233", LINK, OURS),
        image(MANUAL, "DS224+"),
        product_card("DS224+", LINK, MANUAL),
        product_card("Corto", "https://amzn.to/abc", OURS),
    ]}


def test_solo_las_fotos_del_publicador_con_asin():
    assert product_photos(_doc()) == [("QNAP TS-233", "B09MZBK7C8", OURS)]


def test_cambia_la_foto_y_la_ficha_y_nada_mas():
    before = _doc()
    after, seen = swap_urls(before, {OURS: "nueva", "otra": "x"})
    assert seen == {OURS}
    assert before == _doc(), "el original no se modifica"
    assert after["content"][0] == before["content"][0], "el texto no se toca"
    assert after["content"][1]["attrs"]["src"] == "nueva"
    assert after["content"][2]["attrs"]["image_url"] == "nueva"
    assert after["content"][3:5] == before["content"][3:5]
    assert swap_urls(after, {"nueva": OURS})[0] == before
