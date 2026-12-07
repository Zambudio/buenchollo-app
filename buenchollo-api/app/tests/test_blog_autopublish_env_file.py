import pytest

from app.modules.blog_autopublish.infrastructure.env_file import upsert_env, write_env

VALUES = {"GOOGLE_DRIVE_CLIENT_ID": "id-1", "GOOGLE_DRIVE_REFRESH_TOKEN": "tok-1"}


def test_sustituye_las_claves_y_respeta_el_resto():
    text = "# Drive\nGOOGLE_DRIVE_CLIENT_ID=\nAPP_ENV=production\n# GOOGLE_DRIVE_REFRESH_TOKEN=viejo\n"
    assert upsert_env(text, VALUES) == (
        "# Drive\nGOOGLE_DRIVE_CLIENT_ID=id-1\nAPP_ENV=production\n# GOOGLE_DRIVE_REFRESH_TOKEN=viejo\n"
        "\nGOOGLE_DRIVE_REFRESH_TOKEN=tok-1\n"
    )


def test_claves_repetidas_y_finales_de_linea_windows():
    text = "GOOGLE_DRIVE_CLIENT_ID=a\r\nX=1\r\nGOOGLE_DRIVE_CLIENT_ID = b\r\nGOOGLE_DRIVE_REFRESH_TOKEN=c\r\n"
    assert upsert_env(text, VALUES) == (
        "GOOGLE_DRIVE_CLIENT_ID=id-1\r\nX=1\r\nGOOGLE_DRIVE_CLIENT_ID=id-1\r\nGOOGLE_DRIVE_REFRESH_TOKEN=tok-1\r\n"
    )


def test_escribe_en_un_env_existente(tmp_path):
    env = tmp_path / ".env"
    env.write_text("APP_ENV=production\n", encoding="utf-8")
    write_env(env, VALUES)
    assert env.read_text(encoding="utf-8") == (
        "APP_ENV=production\n\nGOOGLE_DRIVE_CLIENT_ID=id-1\nGOOGLE_DRIVE_REFRESH_TOKEN=tok-1\n"
    )
    assert [p.name for p in tmp_path.iterdir()] == [".env"]


def test_no_crea_un_env_que_no_existe(tmp_path):
    with pytest.raises(FileNotFoundError):
        write_env(tmp_path / ".env", VALUES)
