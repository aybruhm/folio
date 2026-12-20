from datetime import datetime
from types import SimpleNamespace

from domain.services.eoy_wrap import investor_kind


def _trade(kind: str, month: int = 1):
    return SimpleNamespace(
        trade_type=SimpleNamespace(value=kind),
        trade_date=datetime(2026, month, 15),
    )


def test_investor_kind_prefers_active_trading_when_rules_overlap():
    trades = [_trade("buy", month) for month in range(1, 7)]
    trades += [_trade("sell", month) for month in range(1, 7)]
    trades += [_trade("dividend"), _trade("dividend")]

    assert investor_kind(trades)["kind"] == "active_trader"


def test_investor_kind_identifies_dividend_collector_before_builder():
    trades = [_trade("buy", month) for month in range(1, 5)]
    trades += [_trade("dividend"), _trade("dividend")]

    assert investor_kind(trades)["kind"] == "dividend_collector"


def test_investor_kind_identifies_steady_builder_and_patient_holder():
    builder = [_trade("buy", month) for month in range(1, 5)]
    patient = [_trade("buy"), _trade("buy")]

    assert investor_kind(builder)["kind"] == "steady_builder"
    assert investor_kind(patient)["kind"] == "patient_holder"


def test_investor_kind_returns_no_activity_for_unclassified_activity():
    assert investor_kind([])["kind"] == "no_activity"
    assert investor_kind([_trade("sell")])["kind"] == "no_activity"
