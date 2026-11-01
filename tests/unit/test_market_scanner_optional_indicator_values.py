from analysis.market_scanner import MarketScanner


def test_momentum_abstains_when_current_or_open_price_is_missing():
    scanner = MarketScanner()

    assert scanner._check_momentum({}, {"price": 100.0, "open_price": None}) == (False, {})
    assert scanner._check_momentum({}, {"price": None, "open_price": 100.0}) == (False, {})


def test_macd_cross_abstains_when_any_indicator_is_missing():
    scanner = MarketScanner()

    assert scanner._check_macd_cross(
        {},
        {"macd": 1.0, "macd_signal": 0.5, "prev_macd": None, "prev_macd_signal": 0.6},
        {},
        bullish=True,
    ) == (False, {})


def test_ma_crossover_abstains_when_any_average_is_missing():
    scanner = MarketScanner()

    assert scanner._check_ma_crossover(
        {"fast_period": 5, "slow_period": 10},
        {"ma_5": 2.0, "ma_10": 1.0, "prev_ma_5": None, "prev_ma_10": 1.5},
        {},
    ) == (False, {})


def test_trend_fallback_abstains_when_price_or_average_is_missing():
    scanner = MarketScanner()

    assert scanner._check_trend({"price": None, "ma_50": 90.0}, uptrend=True) == (False, {})
    assert scanner._check_trend({"price": 100.0, "ma_50": None}, uptrend=True) == (False, {})
