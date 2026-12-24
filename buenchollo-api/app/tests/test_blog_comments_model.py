"""El esquema de pruebas sale de los modelos: tiene que llevar los índices de la migración."""

from app.modules.blog_comments.domain.models import BlogComment


def test_el_modelo_declara_los_indices_de_la_migracion():
    indexes = {index.name: [column.name for column in index.columns] for index in BlogComment.__table__.indexes}
    assert indexes == {
        "ix_blog_comments_blog_post_id": ["blog_post_id"],
        "ix_blog_comments_parent_id": ["parent_id"],
    }
