"""Cliente de Amazon del publicador automático: petición, lectura y errores."""

from datetime import datetime, timezone

import pytest

from app.core.config import Settings
from app.modules.deal_autopilot.domain.rules import Rules
from app.modules.deal_autopilot.domain.targets import BY_KEY
from app.modules.deal_autopilot.infrastructure import amazon_search
from app.modules.deal_autopilot.infrastructure.amazon_search import (
    AmazonPausedError,
    AutopilotAmazonClient,
    BudgetedAmazon,
)
from app.modules.products.application.preview_product_from_url import (
    ProductProviderBusyError,
    ProductProviderUnavailableError,
)

SETTINGS = Settings(amazon_client_id="id", amazon_client_secret="s", amazon_affiliate_tag="nuestro-21")
NOW = datetime(2026, 12, 23, 11, 0, tzinfo=timezone.utc)
ITEM = {
    "asin": "B0ABCDE123",
    "parentASIN": "B0PARENT01",
    "detailPageURL": "https://www.amazon.es/dp/B0ABCDE123?tag=ajeno-21&linkCode=osi",
    "itemInfo": {
        "title": {"displayValue": "LG UltraGear 27GS60F, Monitor, 27\""},
        "byLineInfo": {"brand": {"displayValue": "LG"}},
        "features": {"displayValues": ["180 Hz", "1 ms"]},
    },
    "images": {"primary": {"large": {"url": "https://m.media-amazon.com/a.jpg"}}},
    "offersV2": {"listings": [{
        "isBuyBoxWinner": True,
        "price": {
            "money": {"amount": 99.0, "currency": "EUR"},
            "savingBasis": {"money": {"amount": 149.0}, "savingBasisType": "WAS_PRICE"},
            "savings": {"percentage": 34},
        },
        "availability": {"type": "IN_STOCK"},
        "condition": {"value": "New"},
        "merchantInfo": {"name": "Tienda X"},
        "dealDetails": {"endTime": "2026-12-24T22:59:59Z"},
    }]},
}


class Response:
    def __init__(self, status=200, body=None):
        self.status_code, self._body, self.text = status, body or {}, "{}"

    def json(self):
        return self._body


@pytest.fixture
def http(monkeypatch):
    calls, answers = [], []

    def post(url, json=None, headers=None, timeout=None):
        calls.append((url, json))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(amazon_search.requests, "post", post)
    monkeypatch.setattr(AutopilotAmazonClient, "_get_token", lambda self: "tok")
    return calls, answers


def test_busqueda_pide_los_filtros_y_lee_el_producto(http):
    calls, answers = http
    answers.append(Response(body={"searchResult": {"items": [ITEM, {"sin": "asin"}]}}))
    [offer] = AutopilotAmazonClient(SETTINGS).search_offers(BY_KEY["monitor-gaming"], 2, Rules())
    payload = calls[0][1]
    assert payload["minSavingPercent"] == 15 and payload["minPrice"] == 1200 and payload["itemPage"] == 2
    assert payload["deliveryFlags"] == ["FulfilledByAmazon"] and payload["partnerTag"] == "nuestro-21"
    assert (offer.asin, offer.parent_asin, offer.brand) == ("B0ABCDE123", "B0PARENT01", "LG")
    assert (offer.price, offer.previous_price, offer.discount) == (99.0, 149.0, 33.6)
    assert offer.sold_by_amazon and offer.in_stock and offer.condition == "New"
    assert offer.ends_at == datetime(2026, 12, 24, 22, 59, 59, tzinfo=timezone.utc)
    assert offer.affiliate_url == "https://www.amazon.es/dp/B0ABCDE123?linkCode=osi&tag=nuestro-21"


def test_sin_resultados_no_es_un_error(http):
    http[1].append(Response(404))
    assert AutopilotAmazonClient(SETTINGS).search_offers(BY_KEY["tv"], 1, Rules()) == []


@pytest.mark.parametrize("answer,busy,limited", [
    (Response(429), True, True), (Response(503), True, False), (Response(400), False, False),
    (amazon_search.requests.ConnectionError("x"), True, False),
])
def test_errores(http, answer, busy, limited):
    http[1].append(answer)
    with pytest.raises(ProductProviderUnavailableError) as error:
        AutopilotAmazonClient(SETTINGS).fetch_offers(["B0ABCDE123"])
    assert isinstance(error.value, ProductProviderBusyError) is busy
    assert getattr(error.value, "rate_limited", False) is limited


class Repo:
    def __init__(self, left):
        self.left, self.log = left, []

    async def take_amazon_call(self, limit, now):
        self.log.append(limit)
        self.left -= 1
        return self.left >= 0

    async def commit(self):
        self.log.append("commit")

    async def back_off_amazon(self, now):
        self.log.append("espera")

    async def amazon_answered(self):
        self.log.append("ok")


@pytest.mark.asyncio
async def test_cada_llamada_gasta_del_tope_antes_de_hacerse_y_van_espaciadas(http):
    waits, repo = [], Repo(2)

    async def sleep(seconds):
        waits.append(seconds)

    amazon = BudgetedAmazon(AutopilotAmazonClient(SETTINGS), repo, SETTINGS, sleep=sleep)
    http[1].extend([Response(body={}), Response(body={})])
    await amazon.search(BY_KEY["tv"], 1, Rules(), NOW)
    await amazon.offers(["B0ABCDE123"], NOW)
    assert repo.log == [450, "commit", "ok", 600, "commit", "ok"] and waits == [1.5]
    with pytest.raises(AmazonPausedError):
        await amazon.offers(["B0ABCDE123"], NOW)
    assert len(http[0]) == 2


@pytest.mark.asyncio
async def test_ante_un_429_lo_automatico_se_retira(http):
    repo = Repo(5)
    http[1].append(Response(429))
    with pytest.raises(ProductProviderBusyError):
        await BudgetedAmazon(AutopilotAmazonClient(SETTINGS), repo, SETTINGS).offers(["B0ABCDE123"], NOW)
    assert repo.log == [600, "commit", "espera", "commit"]
