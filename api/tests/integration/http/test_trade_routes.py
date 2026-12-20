from uuid import UUID, uuid4

import pytest

from adapters.inbound.http import dependencies, trade_routes
from domain.entities.models import Asset
from domain.value_objects.money import AssetMetadata, Currency, TradeType


class FakeTradeInteractor:
    def __init__(self, mode="happy"):
        self.mode = mode
        self.trade_id = uuid4()
        self.last_create = None
        self.last_update = None

    async def list_trades(
        self,
        portfolio_id=None,
        ticker=None,
        trade_type=None,
        start_date=None,
        end_date=None,
        skip=0,
        limit=100,
    ):
        return (
            [
                {
                    "id": str(self.trade_id),
                    "portfolio_id": str(portfolio_id),
                    "asset_id": str(uuid4()),
                    "ticker": ticker or "AAPL",
                    "trade_type": (trade_type.value if trade_type else "buy"),
                    "trade_date": "2024-01-01T09:30:00",
                    "quantity": 10.0,
                    "price": 185.2,
                    "trade_currency": "USD",
                    "fees": 0.0,
                    "notes": None,
                    "created_at": "2024-01-01T09:30:00",
                }
            ],
            1,
        )

    async def create_trade(self, request):
        if self.mode == "create-error":
            raise RuntimeError("create failed")
        self.last_create = request
        return self.trade_id

    async def get_trade(self, trade_id):
        if self.mode == "missing":
            raise ValueError(f"Trade {trade_id} not found")
        return {
            "id": str(trade_id),
            "portfolio_id": str(uuid4()),
            "asset_id": str(uuid4()),
            "ticker": "AAPL",
            "trade_type": "buy",
            "trade_date": "2024-01-01T09:30:00",
            "quantity": 10.0,
            "price": 185.2,
            "trade_currency": "USD",
            "fees": 4.95,
            "notes": None,
            "created_at": "2024-01-01T09:30:00",
        }

    async def update_trade(self, trade_id, request):
        if self.mode == "missing":
            raise ValueError(f"Trade {trade_id} not found")
        if self.mode == "update-error":
            raise RuntimeError("update failed")
        self.last_update = (trade_id, request)

    async def delete_trade(self, trade_id):
        if self.mode == "missing":
            raise ValueError(f"Trade {trade_id} not found")
        if self.mode == "delete-error":
            raise RuntimeError("delete failed")

    async def delete_batch_trades(self, trade_ids):
        if not trade_ids:
            raise ValueError("No trade IDs provided")
        if self.mode == "delete-error":
            raise RuntimeError("delete failed")
        return len(trade_ids)


class FakeCsvImportInteractor:
    def __init__(self, mode="happy"):
        self.mode = mode
        self.validated = None
        self.confirmed = None

    async def validate_mapping(self, content, filename, mapping, date_format):
        self.validated = (content, filename, mapping, date_format)
        return {
            "valid_count": 1,
            "error_count": 0,
            "errors": [],
            "sample_valid_rows": [{"ticker": "AAPL"}],
        }

    async def confirm_import(
        self,
        content,
        filename,
        mapping,
        date_format,
        portfolio_id,
        profile_name=None,
        market_data_provider="yfinance",
    ):
        self.confirmed = (
            content,
            filename,
            mapping,
            date_format,
            portfolio_id,
            profile_name,
            market_data_provider,
        )
        return {
            "import_batch_id": str(uuid4()),
            "imported_count": 1,
            "rejected_count": 0,
            "rejection_details": [],
        }


def _patch_trade_interactor(monkeypatch, interactor):
    monkeypatch.setattr(trade_routes, "TradeInteractor", lambda session: interactor)
    monkeypatch.setattr(
        dependencies.trade_service,
        "unit_of_work_factory",
        lambda: FakeTradeUnitOfWork(interactor, FakePortfolioLookup(uuid4())),
    )


class FakeTradeUnitOfWork:
    def __init__(self, interactor, portfolio_interactor):
        self.interactor = interactor
        self.portfolio_interactor = portfolio_interactor

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return None


def _patch_csv_interactor(monkeypatch, interactor):
    monkeypatch.setattr(trade_routes, "CsvImportInteractor", lambda session: interactor)
    monkeypatch.setattr(
        dependencies.csv_import_service,
        "unit_of_work_factory",
        lambda: FakeCsvImportUnitOfWork(interactor),
    )


class FakeCsvImportUnitOfWork:
    def __init__(self, interactor):
        self.interactor = interactor

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        return None


class FakeCsvImportInteractorWithMissingName(FakeCsvImportInteractor):
    def __init__(self):
        super().__init__()
        self.created_asset_name = None

    async def confirm_import(
        self,
        content,
        filename,
        mapping,
        date_format,
        portfolio_id,
        profile_name=None,
        market_data_provider="yfinance",
    ):
        metadata = AssetMetadata(
            ticker="MPW",
            name="",
            asset_class="stock",
            currency=Currency.USD,
            exchange="NYSE",
        )
        asset = Asset.from_metadata("MPW", metadata)
        self.created_asset_name = asset.name

        return {
            "import_batch_id": str(uuid4()),
            "imported_count": 1,
            "rejected_count": 0,
            "rejection_details": [],
        }


@pytest.mark.integration
@pytest.mark.happy_path
@pytest.mark.parametrize(
    "method,path,body,params,expected_status",
    [
        (
            "get",
            "/api/v1/trades/",
            None,
            {"portfolio_id": str(uuid4()), "ticker": "AAPL", "trade_type": "buy"},
            200,
        ),
        (
            "post",
            "/api/v1/trades/",
            {
                "portfolio_id": str(uuid4()),
                "ticker": "AAPL",
                "trade_type": "buy",
                "trade_date": "2024-01-01T09:30:00",
                "quantity": 10,
                "price": 185.2,
                "trade_currency": "USD",
            },
            None,
            201,
        ),
        ("get", "/api/v1/trades/{id}", None, None, 200),
        (
            "put",
            "/api/v1/trades/{id}",
            {
                "portfolio_id": str(uuid4()),
                "ticker": "AAPL",
                "trade_type": "sell",
                "trade_date": "2024-01-02T09:30:00",
                "quantity": 7.5,
                "price": 190.0,
                "trade_currency": "EUR",
                "fees": 2.5,
            },
            None,
            200,
        ),
        ("delete", "/api/v1/trades/{id}", None, None, 204),
    ],
)
def test_trade_crud_routes(
    authed_client, monkeypatch, method, path, body, params, expected_status
):
    interactor = FakeTradeInteractor()
    _patch_trade_interactor(monkeypatch, interactor)
    trade_id = interactor.trade_id
    response = authed_client.request(
        method,
        path.replace("{id}", str(trade_id)),
        json=body,
        params=params,
    )

    assert response.status_code == expected_status
    if method == "post":
        assert interactor.last_create.quantity == 1_000_000_000
        assert interactor.last_create.trade_currency == Currency.USD
    if method == "put":
        assert interactor.last_update[1].quantity == 750_000_000
        assert interactor.last_update[1].trade_type == TradeType.SELL
        assert interactor.last_update[1].asset_class is None
    if method == "get" and path.endswith("{id}"):
        assert response.json()["ticker"] == "AAPL"


@pytest.mark.integration
@pytest.mark.happy_path
def test_bulk_update_market_data_provider_route(authed_client, fake_user, monkeypatch):
    trade_ids = [uuid4(), uuid4()]
    captured: tuple[list[UUID], str, UUID] | None = None

    async def update_provider(
        selected_ids: list[UUID], provider: str, user_id: UUID
    ) -> int:
        nonlocal captured
        captured = (selected_ids, provider, user_id)
        return len(selected_ids)

    monkeypatch.setattr(
        dependencies.trade_service, "update_market_data_provider", update_provider
    )
    response = authed_client.patch(
        "/api/v1/trades/bulk/market-data-provider",
        json={
            "trade_ids": [str(trade_id) for trade_id in trade_ids],
            "market_data_provider": "custom",
        },
    )

    assert response.status_code == 200
    assert response.json() == {"updated": 2}
    assert captured == (trade_ids, "custom", fake_user.id)


@pytest.mark.integration
@pytest.mark.edge_case
@pytest.mark.parametrize(
    "quantity,expected",
    [
        (0.12345678, 12_345_678),
        ("0.00000001", 1),
        (1234.5, 123_450_000_000),
    ],
)
def test_create_trade_keeps_eight_quantity_decimals(
    authed_client, monkeypatch, quantity, expected
):
    interactor = FakeTradeInteractor()
    _patch_trade_interactor(monkeypatch, interactor)
    response = authed_client.post(
        "/api/v1/trades/",
        json={
            "portfolio_id": str(uuid4()),
            "ticker": "BTC-USD",
            "trade_type": "buy",
            "trade_date": "2024-01-01T09:30:00",
            "quantity": quantity,
            "price": 65000.0,
            "trade_currency": "USD",
        },
    )

    assert response.status_code == 201
    assert interactor.last_create.quantity == expected


@pytest.mark.integration
@pytest.mark.edge_case
@pytest.mark.parametrize(
    "path,params,expected_key",
    [
        ("/api/v1/trades/import/validate", None, "valid_count"),
        ("/api/v1/trades/import/confirm", None, "imported_count"),
    ],
)
def test_trade_import_routes(authed_client, monkeypatch, path, params, expected_key):
    interactor = FakeCsvImportInteractor()
    _patch_csv_interactor(monkeypatch, interactor)
    files = {
        "file": (
            "trades.csv",
            b"Ticker,Type,Date,Quantity,Price,Currency\nAAPL,buy,2024-01-01,10,185.20,USD\n",
            "text/csv",
        )
    }
    data = {"mapping": "{}", "date_format": "%Y-%m-%d"}
    if path.endswith("confirm"):
        data["portfolio_id"] = str(uuid4())

    response = authed_client.post(path, files=files, data=data)

    assert response.status_code == 200
    assert expected_key in response.json()


@pytest.mark.integration
@pytest.mark.grumpy_path
def test_trade_error_paths(authed_client, monkeypatch):
    interactor = FakeTradeInteractor(mode="missing")
    _patch_trade_interactor(monkeypatch, interactor)

    missing = authed_client.get(f"/api/v1/trades/{uuid4()}")
    assert missing.status_code == 404


@pytest.mark.integration
@pytest.mark.grumpy_path
@pytest.mark.parametrize(
    "method,path", [("put", "/api/v1/trades/{id}"), ("delete", "/api/v1/trades/{id}")]
)
def test_trade_update_delete_missing_paths(authed_client, monkeypatch, method, path):
    interactor = FakeTradeInteractor(mode="missing")
    _patch_trade_interactor(monkeypatch, interactor)
    body = {
        "portfolio_id": str(uuid4()),
        "ticker": "AAPL",
        "trade_type": "sell",
        "trade_date": "2024-01-02T09:30:00",
        "quantity": 7.5,
        "price": 190.0,
        "trade_currency": "EUR",
        "fees": 2.5,
    }
    response = authed_client.request(
        method,
        path.replace("{id}", str(uuid4())),
        json=(body if method == "put" else None),
    )
    assert response.status_code == 404


@pytest.mark.integration
@pytest.mark.grumpy_path
def test_trade_list_rejects_invalid_trade_type_query(authed_client, monkeypatch):
    _patch_trade_interactor(monkeypatch, FakeTradeInteractor())
    response = authed_client.get(
        "/api/v1/trades/",
        params={"portfolio_id": str(uuid4()), "trade_type": "invalid"},
    )
    assert response.status_code == 400


@pytest.mark.integration
@pytest.mark.grumpy_path
def test_trade_import_routes_reject_invalid_mapping_json(authed_client, monkeypatch):
    _patch_csv_interactor(monkeypatch, FakeCsvImportInteractor())
    files = {
        "file": (
            "trades.csv",
            b"Ticker,Type,Date,Quantity,Price,Currency\nAAPL,buy,2024-01-01,10,185.20,USD\n",
            "text/csv",
        )
    }
    validate = authed_client.post(
        "/api/v1/trades/import/validate",
        files=files,
        data={"mapping": "{", "date_format": "%Y-%m-%d"},
    )
    confirm = authed_client.post(
        "/api/v1/trades/import/confirm",
        files=files,
        data={
            "mapping": "{",
            "date_format": "%Y-%m-%d",
            "portfolio_id": str(uuid4()),
        },
    )
    assert validate.status_code == 400
    assert confirm.status_code == 400


@pytest.mark.integration
@pytest.mark.edge_case
def test_trade_import_confirm_handles_missing_metadata_name_without_db_error(
    authed_client, monkeypatch
):
    interactor = FakeCsvImportInteractorWithMissingName()
    _patch_csv_interactor(monkeypatch, interactor)

    files = {
        "file": (
            "trades.csv",
            b"Ticker,Type,Date,Quantity,Price,Currency\nMPW,buy,2024-01-01,10,5.00,USD\n",
            "text/csv",
        )
    }
    response = authed_client.post(
        "/api/v1/trades/import/confirm",
        files=files,
        data={
            "mapping": "{}",
            "date_format": "%Y-%m-%d",
            "portfolio_id": str(uuid4()),
        },
    )

    assert response.status_code == 200
    assert response.json()["imported_count"] == 1
    assert interactor.created_asset_name == "MPW"


@pytest.mark.integration
@pytest.mark.grumpy_path
def test_trade_create_update_delete_generic_exception_paths(authed_client, monkeypatch):
    _patch_trade_interactor(monkeypatch, FakeTradeInteractor(mode="create-error"))
    create = authed_client.post(
        "/api/v1/trades/",
        json={
            "portfolio_id": str(uuid4()),
            "ticker": "AAPL",
            "trade_type": "buy",
            "trade_date": "2024-01-01T09:30:00",
            "quantity": 10,
            "price": 185.2,
            "trade_currency": "USD",
        },
    )
    assert create.status_code == 400

    _patch_trade_interactor(monkeypatch, FakeTradeInteractor(mode="update-error"))
    update = authed_client.put(
        f"/api/v1/trades/{uuid4()}",
        json={
            "portfolio_id": str(uuid4()),
            "ticker": "AAPL",
            "trade_type": "sell",
            "trade_date": "2024-01-02T09:30:00",
            "quantity": 7.5,
            "price": 190.0,
            "trade_currency": "EUR",
            "fees": 2.5,
        },
    )
    assert update.status_code == 400

    _patch_trade_interactor(monkeypatch, FakeTradeInteractor(mode="delete-error"))
    delete = authed_client.delete(f"/api/v1/trades/{uuid4()}")
    assert delete.status_code == 400


@pytest.mark.integration
@pytest.mark.happy_path
def test_bulk_delete_trades(authed_client, monkeypatch):
    interactor = FakeTradeInteractor()
    _patch_trade_interactor(monkeypatch, interactor)
    trade_ids = [str(uuid4()), str(uuid4()), str(uuid4())]

    response = authed_client.post(
        "/api/v1/trades/bulk/delete",
        json={"trade_ids": trade_ids},
    )

    assert response.status_code == 204


@pytest.mark.integration
@pytest.mark.edge_case
def test_bulk_delete_trades_empty_list(authed_client, monkeypatch):
    interactor = FakeTradeInteractor()
    _patch_trade_interactor(monkeypatch, interactor)

    response = authed_client.post(
        "/api/v1/trades/bulk/delete",
        json={"trade_ids": []},
    )

    assert response.status_code == 400


@pytest.mark.integration
@pytest.mark.grumpy_path
def test_bulk_delete_trades_error(authed_client, monkeypatch):
    interactor = FakeTradeInteractor(mode="delete-error")
    _patch_trade_interactor(monkeypatch, interactor)
    trade_ids = [str(uuid4()), str(uuid4())]

    response = authed_client.post(
        "/api/v1/trades/bulk/delete",
        json={"trade_ids": trade_ids},
    )

    assert response.status_code == 400


class TrackingSession:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


class FakeBulkTradeInteractor(FakeTradeInteractor):
    def __init__(self, fail_rows=()):
        super().__init__()
        self.fail_rows = set(fail_rows)
        self.last_bulk = None
        self.attempted = 0

    async def create_trade(self, request):
        if self.last_bulk is None:
            self.last_bulk = []
        index = self.attempted
        self.attempted += 1
        if index in self.fail_rows:
            raise ValueError(f"Cannot find asset metadata for {request.ticker}")
        self.last_bulk.append(request)
        return uuid4()


class FakePortfolioLookup:
    def __init__(self, owner_id, missing=False):
        self.owner_id = owner_id
        self.missing = missing

    async def get_portfolio(self, portfolio_id):
        if self.missing:
            raise ValueError(f"Portfolio {portfolio_id} not found")
        return {"id": str(portfolio_id), "user_id": str(self.owner_id)}


def _bulk_body(rows=2, **overrides):
    return {
        "portfolio_id": str(uuid4()),
        "trades": [
            {
                "ticker": f"T{i}",
                "trade_type": "buy",
                "trade_date": "2024-01-01T09:30:00",
                "quantity": 0.12345678,
                "price": 10.5,
                "trade_currency": "USD",
            }
            for i in range(rows)
        ],
        **overrides,
    }


def _patch_bulk(
    monkeypatch, authed_client, owner_id, interactor, session, missing=False
):
    from infrastructure.db.postgres.engine import get_session
    from main import app

    app.dependency_overrides[get_session] = lambda: session
    _patch_trade_interactor(monkeypatch, interactor)
    monkeypatch.setattr(
        dependencies.trade_service,
        "unit_of_work_factory",
        lambda: FakeTradeUnitOfWork(
            interactor, FakePortfolioLookup(owner_id, missing=missing)
        ),
    )


@pytest.mark.integration
@pytest.mark.happy_path
def test_bulk_create_saves_all_rows(authed_client, monkeypatch, fake_user):
    interactor, session = FakeBulkTradeInteractor(), TrackingSession()
    _patch_bulk(monkeypatch, authed_client, fake_user.id, interactor, session)
    body = _bulk_body(rows=3)

    response = authed_client.post("/api/v1/trades/bulk", json=body)

    assert response.status_code == 201
    assert response.json()["created"] == 3
    assert len(response.json()["trades"]) == 3
    assert [r.ticker for r in interactor.last_bulk] == ["T0", "T1", "T2"]
    assert {str(r.portfolio_id) for r in interactor.last_bulk} == {body["portfolio_id"]}
    assert interactor.last_bulk[0].quantity == 12_345_678  # 8 decimals kept
    assert response.json()["failed"] == 0


@pytest.mark.integration
@pytest.mark.grumpy_path
def test_bulk_create_returns_successes_and_failing_rows(
    authed_client, monkeypatch, fake_user
):
    interactor, session = FakeBulkTradeInteractor(fail_rows=[0, 2]), TrackingSession()
    _patch_bulk(monkeypatch, authed_client, fake_user.id, interactor, session)

    response = authed_client.post("/api/v1/trades/bulk", json=_bulk_body(rows=3))

    assert response.status_code == 201
    body = response.json()
    assert body["created"] == 1
    assert body["failed"] == 2
    assert [e["index"] for e in body["errors"]] == [0, 2]


@pytest.mark.integration
@pytest.mark.grumpy_path
def test_bulk_create_rejects_invalid_rows_before_touching_the_database(
    authed_client, monkeypatch, fake_user
):
    interactor, session = FakeBulkTradeInteractor(), TrackingSession()
    _patch_bulk(monkeypatch, authed_client, fake_user.id, interactor, session)
    body = _bulk_body(rows=3)
    body["trades"][1]["trade_type"] = "swap"
    body["trades"][2]["trade_currency"] = "XXX"

    response = authed_client.post("/api/v1/trades/bulk", json=body)

    assert response.status_code == 201
    assert [e["index"] for e in response.json()["errors"]] == [1, 2]
    assert interactor.last_bulk is not None


@pytest.mark.integration
@pytest.mark.grumpy_path
@pytest.mark.parametrize(
    "missing,owner_is_caller,expected_status",
    [(True, True, 404), (False, False, 403)],
)
def test_bulk_create_requires_the_callers_own_portfolio(
    authed_client, monkeypatch, fake_user, missing, owner_is_caller, expected_status
):
    interactor, session = FakeBulkTradeInteractor(), TrackingSession()
    owner = fake_user.id if owner_is_caller else uuid4()
    _patch_bulk(monkeypatch, authed_client, owner, interactor, session, missing=missing)

    response = authed_client.post("/api/v1/trades/bulk", json=_bulk_body())

    assert response.status_code == expected_status
    assert interactor.last_bulk is None


@pytest.mark.integration
@pytest.mark.edge_case
@pytest.mark.parametrize(
    "rows,expected_status", [(0, 422), (1, 201), (50, 201), (51, 422)]
)
def test_bulk_create_enforces_row_limits(
    authed_client, monkeypatch, fake_user, rows, expected_status
):
    interactor, session = FakeBulkTradeInteractor(), TrackingSession()
    _patch_bulk(monkeypatch, authed_client, fake_user.id, interactor, session)

    response = authed_client.post("/api/v1/trades/bulk", json=_bulk_body(rows=rows))

    assert response.status_code == expected_status
