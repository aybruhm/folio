from datetime import date


def investor_kind(trades: list) -> dict[str, str]:
    buys = 0
    sells = 0
    dividend_events = 0
    buy_months: set[tuple[int, int]] = set()

    for trade in trades:
        trade_type = trade.trade_type.value
        if trade_type == "buy":
            buys += 1
            trade_date = trade.trade_date
            day = trade_date.date() if hasattr(trade_date, "date") else trade_date
            buy_months.add((day.year, day.month))
        elif trade_type == "sell":
            sells += 1
        elif trade_type == "dividend":
            dividend_events += 1

    events = buys + sells
    if events >= 10 and sells / events >= 0.5:
        return {
            "kind": "active_trader",
            "label": "Active Trader",
            "description": "You were regularly in and out of positions.",
        }
    if dividend_events >= 2:
        return {
            "kind": "dividend_collector",
            "label": "Dividend Collector",
            "description": "Your holdings paid you dividends throughout the year.",
        }
    if buys > sells and len(buy_months) >= 4:
        return {
            "kind": "steady_builder",
            "label": "Steady Builder",
            "description": "You kept adding to your investments across the year.",
        }
    if 1 <= events <= 3 and sells == 0:
        return {
            "kind": "patient_holder",
            "label": "Patient Holder",
            "description": "You mostly stayed invested and let your holdings work.",
        }
    return {
        "kind": "no_activity",
        "label": "No Activity",
        "description": "There was little recorded investing activity this year.",
    }


def trade_day(trade) -> date:
    value = trade.trade_date
    return value.date() if hasattr(value, "date") else value
