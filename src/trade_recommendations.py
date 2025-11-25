"""
Trade Recommendations Module
Generates specific trade setups based on Forward Factor signals
"""

import pandas as pd
from typing import Optional, List, Dict
from dataclasses import dataclass
from data_fetcher import OptionChainData


@dataclass
class TradeRecommendation:
    """Specific trade recommendation with strikes and contracts"""
    ticker: str
    spot_price: float
    strategy: str  # "Calendar Spread", "Diagonal Spread"

    # Front leg (SELL)
    front_exp: str
    front_dte: int
    front_strike: float
    front_type: str  # "CALL" or "PUT"
    front_price: float
    front_iv: float

    # Back leg (BUY)
    back_exp: str
    back_dte: int
    back_strike: float
    back_type: str  # "CALL" or "PUT"
    back_price: float
    back_iv: float

    # Trade metrics
    net_debit: float  # Cost to enter
    max_profit: float  # Estimated max profit
    max_loss: float  # Max loss (debit paid)
    breakeven: Optional[float]

    # Risk metrics
    delta_neutral: bool  # Is it roughly delta neutral?
    theta: float  # Daily theta (estimated)
    vega: float  # Vega exposure (estimated)

    # Recommendation
    confidence: str  # "High", "Medium", "Low"
    notes: List[str]


def generate_calendar_spread(
    ticker: str,
    spot_price: float,
    front_chain: OptionChainData,
    back_chain: OptionChainData,
    strike_selection: str = "atm"
) -> Optional[TradeRecommendation]:
    """
    Generate calendar spread recommendation

    Args:
        ticker: Stock symbol
        spot_price: Current stock price
        front_chain: Front expiration option chain
        back_chain: Back expiration option chain
        strike_selection: "atm", "otm_call", "otm_put"

    Returns:
        TradeRecommendation or None
    """
    if front_chain is None or back_chain is None:
        return None

    # Select strike based on strategy
    if strike_selection == "atm":
        strike = front_chain.atm_strike
        option_type = "CALL"  # ATM calendar typically uses calls
    elif strike_selection == "otm_call":
        # 5% OTM call calendar
        strike = _find_nearest_strike(front_chain.calls, spot_price * 1.05)
        option_type = "CALL"
    elif strike_selection == "otm_put":
        # 5% OTM put calendar
        strike = _find_nearest_strike(front_chain.puts, spot_price * 0.95)
        option_type = "PUT"
    else:
        strike = front_chain.atm_strike
        option_type = "CALL"

    # Get option prices
    if option_type == "CALL":
        front_opt = front_chain.calls[front_chain.calls['strike'] == strike]
        back_opt = back_chain.calls[back_chain.calls['strike'] == strike]
    else:
        front_opt = front_chain.puts[front_chain.puts['strike'] == strike]
        back_opt = back_chain.puts[back_chain.puts['strike'] == strike]

    if front_opt.empty or back_opt.empty:
        return None

    # Extract prices (use mid of bid-ask)
    front_bid = front_opt['bid'].iloc[0]
    front_ask = front_opt['ask'].iloc[0]
    front_price = (front_bid + front_ask) / 2 if front_bid > 0 and front_ask > 0 else 0

    back_bid = back_opt['bid'].iloc[0]
    back_ask = back_opt['ask'].iloc[0]
    back_price = (back_bid + back_ask) / 2 if back_bid > 0 and back_ask > 0 else 0

    if front_price <= 0 or back_price <= 0:
        return None

    # Calendar spread: BUY back, SELL front (net debit)
    net_debit = (back_price - front_price) * 100  # Per share -> per contract

    # Max loss = debit paid
    max_loss = net_debit

    # Max profit approximation (when front expires worthless, back retains value)
    # Conservative estimate: 30-50% of debit paid
    max_profit = net_debit * 0.40

    # IV extraction
    front_iv = front_opt['impliedVolatility'].iloc[0]
    back_iv = back_opt['impliedVolatility'].iloc[0]

    # Estimated Greeks (rough approximations)
    # Calendar spreads are typically delta-neutral at ATM
    delta_neutral = abs(strike - spot_price) / spot_price < 0.02  # Within 2%

    # Theta: Calendars are theta positive (front decays faster)
    theta = front_price * 0.05  # ~5% per day decay differential

    # Vega: Long vega (benefit from IV increase)
    vega = (back_price - front_price) * 0.10

    # Confidence based on IV differential and liquidity
    iv_diff = front_iv - back_iv
    if iv_diff > 0.05 and front_chain.bid_ask_spread_pct < 5:
        confidence = "High"
    elif iv_diff > 0.03:
        confidence = "Medium"
    else:
        confidence = "Low"

    # Notes
    notes = []
    notes.append(f"Sell front {option_type} @ {strike:.2f}, Buy back {option_type} @ {strike:.2f}")
    notes.append(f"Net debit: ${net_debit:.2f} per spread")
    notes.append(f"Front IV: {front_iv*100:.1f}%, Back IV: {back_iv*100:.1f}%")

    if delta_neutral:
        notes.append("Delta-neutral at entry (directional bias minimal)")
    else:
        notes.append(f"Slight {'bullish' if strike > spot_price else 'bearish'} bias")

    return TradeRecommendation(
        ticker=ticker,
        spot_price=spot_price,
        strategy="Calendar Spread",
        front_exp=front_chain.expiration.strftime('%Y-%m-%d'),
        front_dte=front_chain.dte,
        front_strike=strike,
        front_type=option_type,
        front_price=front_price,
        front_iv=front_iv,
        back_exp=back_chain.expiration.strftime('%Y-%m-%d'),
        back_dte=back_chain.dte,
        back_strike=strike,
        back_type=option_type,
        back_price=back_price,
        back_iv=back_iv,
        net_debit=net_debit,
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven=strike,  # Approximate
        delta_neutral=delta_neutral,
        theta=theta,
        vega=vega,
        confidence=confidence,
        notes=notes
    )


def generate_diagonal_spread(
    ticker: str,
    spot_price: float,
    front_chain: OptionChainData,
    back_chain: OptionChainData,
    bullish: bool = True
) -> Optional[TradeRecommendation]:
    """
    Generate diagonal spread recommendation (different strikes)

    Args:
        ticker: Stock symbol
        spot_price: Current stock price
        front_chain: Front expiration option chain
        back_chain: Back expiration option chain
        bullish: True for bullish diagonal, False for bearish

    Returns:
        TradeRecommendation or None
    """
    if front_chain is None or back_chain is None:
        return None

    if bullish:
        # Bullish: Sell front OTM call, Buy back ATM/ITM call
        front_strike = _find_nearest_strike(front_chain.calls, spot_price * 1.05)
        back_strike = front_chain.atm_strike
        option_type = "CALL"
        chains = (front_chain.calls, back_chain.calls)
    else:
        # Bearish: Sell front OTM put, Buy back ATM/ITM put
        front_strike = _find_nearest_strike(front_chain.puts, spot_price * 0.95)
        back_strike = front_chain.atm_strike
        option_type = "PUT"
        chains = (front_chain.puts, back_chain.puts)

    front_opt = chains[0][chains[0]['strike'] == front_strike]
    back_opt = chains[1][chains[1]['strike'] == back_strike]

    if front_opt.empty or back_opt.empty:
        return None

    # Get prices
    front_price = (front_opt['bid'].iloc[0] + front_opt['ask'].iloc[0]) / 2
    back_price = (back_opt['bid'].iloc[0] + back_opt['ask'].iloc[0]) / 2

    if front_price <= 0 or back_price <= 0:
        return None

    net_debit = (back_price - front_price) * 100
    max_loss = net_debit
    max_profit = abs(back_strike - front_strike) * 100 - net_debit

    front_iv = front_opt['impliedVolatility'].iloc[0]
    back_iv = back_opt['impliedVolatility'].iloc[0]

    # Diagonals have directional bias
    delta_neutral = False
    theta = front_price * 0.04
    vega = (back_price - front_price) * 0.08

    notes = []
    notes.append(f"{'Bullish' if bullish else 'Bearish'} diagonal spread")
    notes.append(f"Sell front {option_type} @ {front_strike:.2f}, Buy back {option_type} @ {back_strike:.2f}")
    notes.append(f"Net debit: ${net_debit:.2f} per spread")
    notes.append(f"Max profit if closes at {front_strike:.2f} at front expiration")

    return TradeRecommendation(
        ticker=ticker,
        spot_price=spot_price,
        strategy=f"{'Bullish' if bullish else 'Bearish'} Diagonal Spread",
        front_exp=front_chain.expiration.strftime('%Y-%m-%d'),
        front_dte=front_chain.dte,
        front_strike=front_strike,
        front_type=option_type,
        front_price=front_price,
        front_iv=front_iv,
        back_exp=back_chain.expiration.strftime('%Y-%m-%d'),
        back_dte=back_chain.dte,
        back_strike=back_strike,
        back_type=option_type,
        back_price=back_price,
        back_iv=back_iv,
        net_debit=net_debit,
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven=None,  # Complex for diagonals
        delta_neutral=delta_neutral,
        theta=theta,
        vega=vega,
        confidence="Medium",
        notes=notes
    )


def _find_nearest_strike(options: pd.DataFrame, target_price: float) -> float:
    """Find strike nearest to target price"""
    if options.empty:
        return target_price

    strikes = options['strike'].tolist()
    return min(strikes, key=lambda x: abs(x - target_price))


def format_trade_recommendation(rec: TradeRecommendation) -> str:
    """Format trade recommendation for display"""
    lines = [
        f"\n{'='*70}",
        f"TRADE RECOMMENDATION: {rec.ticker}",
        f"{'='*70}",
        f"",
        f"Strategy: {rec.strategy}",
        f"Spot Price: ${rec.spot_price:.2f}",
        f"Confidence: {rec.confidence}",
        f"",
        f"--- FRONT LEG (SELL) ---",
        f"  {rec.front_type} Strike: ${rec.front_strike:.2f}",
        f"  Expiration: {rec.front_exp} ({rec.front_dte} DTE)",
        f"  Price: ${rec.front_price:.2f}",
        f"  IV: {rec.front_iv*100:.1f}%",
        f"",
        f"--- BACK LEG (BUY) ---",
        f"  {rec.back_type} Strike: ${rec.back_strike:.2f}",
        f"  Expiration: {rec.back_exp} ({rec.back_dte} DTE)",
        f"  Price: ${rec.back_price:.2f}",
        f"  IV: {rec.back_iv*100:.1f}%",
        f"",
        f"--- TRADE METRICS ---",
        f"  Net Debit: ${rec.net_debit:.2f} per spread",
        f"  Max Profit: ${rec.max_profit:.2f} (~{(rec.max_profit/rec.net_debit)*100:.0f}% return)",
        f"  Max Loss: ${rec.max_loss:.2f} (debit paid)",
        f"  Theta: ${rec.theta:.2f}/day",
        f"  Vega: {rec.vega:.2f}",
        f"",
        f"--- NOTES ---"
    ]

    for note in rec.notes:
        lines.append(f"  • {note}")

    lines.append("")
    lines.append("="*70)

    return "\n".join(lines)
