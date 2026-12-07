import pytest

from app.modules.blog.api.schemas import BlogPostCreate, BlogPostUpdate


@pytest.mark.parametrize("schema", [BlogPostCreate, BlogPostUpdate])
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("slug-suelto", None),
        ("  ", None),
        ("/blog/canonico", "/blog/canonico"),
        ("HTTPS://example.com/canonical", "HTTPS://example.com/canonical"),
    ],
)
def test_canonical_url_se_normaliza_a_url_o_none(schema, value, expected):
    obj = schema(title="Artículo válido", canonical_url=value) if schema is BlogPostCreate else schema(canonical_url=value)
    assert obj.canonical_url == expected
