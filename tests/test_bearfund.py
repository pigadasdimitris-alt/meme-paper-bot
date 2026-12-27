from datetime import timedelta, datetime, timezone

from bot import bearfund, engine, majors, compress


def _now():
    return datetime(2026, 12, 28, 0, 10, tzinfo=timezone.utc)


def bars(bear):
    return [(i * 86400, 200 - i * 0.5 if bear else 100 + i * 0.5) for i in range(120)]


def ctx():
    return {c: (100.0, 0.00001) for c in compress.COINS}


def funds():
    return lambda c, s: {"DOGE": 0.05, "ADA": 0.04, "XRP": 0.03}.get(c, 0.0)


def test_no_entry_in_bull_market():
    now = _now()
    st = majors.new_state(now, bearfund.EPOCH, "bearfund")
    bearfund.cycle(st, now, daily_fn=lambda c, s: bars(False), ctx_fn=ctx, fund_fn=funds())
    assert not st["positions"] and st["start_balance"] == bearfund.START
    assert abs(majors.equity(st) - bearfund.START) < 1e-9


def test_enters_top_funding_in_bear_once_per_day_and_closes_after_7_days():
    now = _now()
    st = majors.new_state(now, bearfund.EPOCH, "bearfund")
    kw = dict(daily_fn=lambda c, s: bars(True), ctx_fn=ctx, fund_fn=funds())
    bearfund.cycle(st, now, **kw)
    assert sorted(p["coin"] for p in st["positions"]) == ["ADA", "DOGE", "XRP"]
    invested = sum(p["notional"] for p in st["positions"])
    assert abs(invested - bearfund.START / 7 / (1 + compress.FEE + 0.001) * 1) < 0.2
    bearfund.cycle(st, now + timedelta(minutes=30), **kw)
    assert len(st["positions"]) == 3          # ίδια μέρα: τίποτα νέο
    later = now + timedelta(days=7, minutes=1)
    bearfund.cycle(st, later, **kw)
    assert len(st["closed"]) == 3
    assert any(p["opened_s"] == int(later.timestamp()) for p in st["positions"])   # νέο tranche
    assert 24 < majors.equity(st) < 26


def test_short_gains_when_price_falls_and_funding_accrues():
    now = _now()
    st = majors.new_state(now, bearfund.EPOCH, "bearfund")
    kw = dict(daily_fn=lambda c, s: bars(True), fund_fn=funds())
    bearfund.cycle(st, now, ctx_fn=ctx, **kw)
    e0 = majors.equity(st)
    down = lambda: {c: (90.0, 0.00001) for c in compress.COINS}
    bearfund.cycle(st, now + timedelta(hours=2), ctx_fn=down, **kw)
    assert majors.equity(st) > e0
    assert all(p["funding"] > 0 for p in st["positions"])
