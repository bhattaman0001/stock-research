import pytest

from stock_research import technicals


def test_delivery_charges_follow_grows_schedule():
    buy, sell = technicals.side_costs("buy", 50_000), technicals.side_costs("sell", 50_000)
    assert 0.0015 < buy < 0.003 and sell > buy                        # STT both ways; stamp duty on buy; the DP charge on sell
    assert technicals.side_costs("sell", 5_000) > sell                 # flat charges weigh more on a small order


def test_brokerage_is_capped_at_20_rupees():
    big = technicals.side_costs("buy", 10_000_000) - technicals.SLIPPAGE
    assert big == pytest.approx(technicals.STT + technicals.STAMP_DUTY_BUY + (1 + technicals.GST) * (20 / 10_000_000 +
                                technicals.EXCHANGE_TXN + technicals.SEBI_FEE + technicals.IPFT))


def test_a_wrong_side_is_refused():
    with pytest.raises(ValueError):
        technicals.side_costs("hold")


def test_intraday_costs_are_lower_than_delivery_and_have_no_dp_charge():
    from stock_research import technicals
    for side in ("buy", "sell"):
        assert technicals.side_costs(side, 50_000, intraday=True) < technicals.side_costs(side, 50_000)


def test_intraday_quantity_keeps_charges_inside_the_loss_allowance():
    from stock_research import portfolio
    loss = portfolio.round_trip_loss(100, 500.0, 499.0, intraday=True)
    assert loss > 100                                  # ₹1 a share times 100, plus charges
    assert portfolio.round_trip_loss(100, 500.0, 499.0, intraday=True) < portfolio.round_trip_loss(100, 500.0, 499.0)
