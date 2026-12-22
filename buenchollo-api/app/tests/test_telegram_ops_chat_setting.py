"""`TELEGRAM_OPS_CHAT_ID`: chat privado para avisos de operación, separado del
canal admin (que en producción es el canal público de chollos)."""
from app.core.config import Settings


def test_por_defecto_vacio_y_se_lee_del_entorno(monkeypatch):
    assert Settings(telegram_enabled=True).telegram_ops_chat_id == ""
    monkeypatch.setenv("TELEGRAM_OPS_CHAT_ID", "12345")
    assert Settings(telegram_enabled=True).telegram_ops_chat_id == "12345"


def test_se_vacia_con_telegram_desactivado():
    assert Settings(telegram_enabled=False, telegram_ops_chat_id="12345").telegram_ops_chat_id == ""
