"""Calendario del publicador automático del blog."""

from datetime import date

from app.modules.blog_autopublish.domain.calendar import (
    publication_days,
    publish_at,
    publishes_today,
)

MONDAY = date(2026, 12, 7)
FRIDAY = date(2026, 12, 11)
SATURDAY = date(2026, 12, 12)
SUNDAY = date(2026, 12, 13)


def test_con_siete_o_mas_pendientes_publica_cada_dia():
    assert publication_days(MONDAY, 7) == [date(2026, 12, d) for d in range(7, 14)]
    assert publishes_today(MONDAY, 12)


def test_con_pocos_pendientes_prioriza_el_fin_de_semana():
    assert publication_days(MONDAY, 1) == [SATURDAY]
    assert publication_days(MONDAY, 2) == [SATURDAY, SUNDAY]
    assert publication_days(MONDAY, 3) == [FRIDAY, SATURDAY, SUNDAY]
    assert not publishes_today(MONDAY, 3)


def test_entre_semana_alterna_dias():
    # Tras el fin de semana y el viernes: miércoles antes que jueves o martes.
    assert publication_days(MONDAY, 4) == [date(2026, 12, 9), FRIDAY, SATURDAY, SUNDAY]


def test_solo_cuenta_lo_que_queda_de_semana():
    assert publication_days(SATURDAY, 5) == [SATURDAY, SUNDAY]
    assert publication_days(SUNDAY, 1) == [SUNDAY]


def test_sin_pendientes_no_publica():
    assert publication_days(MONDAY, 0) == []
    assert not publishes_today(SATURDAY, 0)


def test_publica_a_las_21_de_madrid_con_horario_de_invierno_y_verano():
    assert publish_at(MONDAY).isoformat() == "2026-12-07T21:00:00+01:00"
    assert publish_at(date(2026, 7, 6)).isoformat() == "2026-07-06T21:00:00+02:00"
