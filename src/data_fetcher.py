"""
Data Fetcher Module
Pulls spot prices, option chains, and IVs via yfinance
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Tuple
from dataclasses import dataclass


@dataclass
class OptionChainData:
    """Container for option chain data at a specific expiration"""
    ticker: str
    expiration: datetime
    dte: int
    spot_price: float
    calls: pd.DataFrame
    puts: pd.DataFrame
    atm_call_iv: float
    atm_put_iv: float
    atm_iv: float  # Average of call/put
    atm_strike: float
    bid_ask_spread_pct: float
    total_volume: int
    total_oi: int


@dataclass 
class TickerData:
    """Container for all ticker data"""
    ticker: str
    spot_price: float
    expirations: List[datetime]
    option_chains: Dict[str, OptionChainData]
    historical_prices: pd.DataFrame
    earnings_dates: List[datetime]
    dividend_dates: List[datetime]


def get_ticker_data(ticker: str, lookback_days: int = 365) -> Optional[TickerData]:
    """
    Fetch all relevant data for a ticker
    
    Args:
        ticker: Stock symbol
        lookback_days: Days of historical data for HV calculation
        
    Returns:
        TickerData object or None if failed
    """
    try:
        stock = yf.Ticker(ticker)
        
        # Get spot price
        info = stock.info
        spot_price = info.get('regularMarketPrice') or info.get('previousClose')
        
        if not spot_price:
            hist = stock.history(period='1d')
            if not hist.empty:
                spot_price = hist['Close'].iloc[-1]
            else:
                print(f"[{ticker}] Could not get spot price")
                return None
        
        # Get historical prices for HV calculation
        end_date = datetime.now()
        start_date = end_date - timedelta(days=lookback_days)
        historical = stock.history(start=start_date, end=end_date)
        
        # Get option expirations
        try:
            expirations = [datetime.strptime(exp, '%Y-%m-%d') for exp in stock.options]
        except Exception as e:
            print(f"[{ticker}] No options available: {e}")
            return None
        
        # Get earnings dates
        earnings_dates = _get_earnings_dates(stock)
        
        # Get dividend dates  
        dividend_dates = _get_dividend_dates(stock)
        
        return TickerData(
            ticker=ticker,
            spot_price=spot_price,
            expirations=expirations,
            option_chains={},  # Populated separately
            historical_prices=historical,
            earnings_dates=earnings_dates,
            dividend_dates=dividend_dates
        )
        
    except Exception as e:
        print(f"[{ticker}] Error fetching data: {e}")
        return None


def get_option_chain(stock: yf.Ticker, expiration: str, spot_price: float) -> Optional[OptionChainData]:
    """
    Fetch option chain for a specific expiration
    
    Args:
        stock: yfinance Ticker object
        expiration: Expiration date string (YYYY-MM-DD)
        spot_price: Current spot price
        
    Returns:
        OptionChainData or None
    """
    try:
        chain = stock.option_chain(expiration)
        calls = chain.calls
        puts = chain.puts
        
        if calls.empty or puts.empty:
            return None
        
        # Calculate DTE
        exp_date = datetime.strptime(expiration, '%Y-%m-%d')
        dte = (exp_date - datetime.now()).days
        
        if dte < 1:
            return None
        
        # Find ATM strike (closest to spot)
        all_strikes = sorted(set(calls['strike'].tolist() + puts['strike'].tolist()))
        atm_strike = min(all_strikes, key=lambda x: abs(x - spot_price))
        
        # Get ATM IVs
        atm_call = calls[calls['strike'] == atm_strike]
        atm_put = puts[puts['strike'] == atm_strike]
        
        atm_call_iv = atm_call['impliedVolatility'].iloc[0] if not atm_call.empty else np.nan
        atm_put_iv = atm_put['impliedVolatility'].iloc[0] if not atm_put.empty else np.nan
        
        # Average IV (handle NaN)
        ivs = [iv for iv in [atm_call_iv, atm_put_iv] if not np.isnan(iv)]
        atm_iv = np.mean(ivs) if ivs else np.nan
        
        # Calculate bid-ask spread % at ATM
        bid_ask_spread_pct = _calculate_atm_spread(atm_call, atm_put, spot_price)
        
        # Total volume and OI
        total_volume = int(calls['volume'].sum() + puts['volume'].sum())
        total_oi = int(calls['openInterest'].sum() + puts['openInterest'].sum())
        
        return OptionChainData(
            ticker=stock.ticker,
            expiration=exp_date,
            dte=dte,
            spot_price=spot_price,
            calls=calls,
            puts=puts,
            atm_call_iv=atm_call_iv,
            atm_put_iv=atm_put_iv,
            atm_iv=atm_iv,
            atm_strike=atm_strike,
            bid_ask_spread_pct=bid_ask_spread_pct,
            total_volume=total_volume,
            total_oi=total_oi
        )
        
    except Exception as e:
        print(f"Error fetching chain for {expiration}: {e}")
        return None


def find_nearest_expiration(expirations: List[datetime], target_dte: int,
                            buffer_days: int = 15) -> Optional[datetime]:
    """
    Find expiration closest to target DTE within buffer

    Args:
        expirations: List of available expirations
        target_dte: Target days to expiration
        buffer_days: Acceptable range (+/-)

    Returns:
        Best matching expiration or None
    """
    now = datetime.now()
    target_date = now + timedelta(days=target_dte)

    valid_exps = []
    for exp in expirations:
        # Strip timezone info for comparison
        exp_naive = exp.replace(tzinfo=None) if hasattr(exp, 'tzinfo') and exp.tzinfo else exp
        dte = (exp_naive - now).days
        if abs(dte - target_dte) <= buffer_days:
            valid_exps.append((exp_naive, abs(dte - target_dte)))
    
    if not valid_exps:
        return None
    
    # Return closest to target
    valid_exps.sort(key=lambda x: x[1])
    return valid_exps[0][0]


def _get_earnings_dates(stock: yf.Ticker) -> List[datetime]:
    """Extract upcoming earnings dates"""
    try:
        calendar = stock.calendar
        if calendar is not None and not calendar.empty:
            # Handle both Series and DataFrame returns
            if isinstance(calendar, pd.DataFrame):
                if 'Earnings Date' in calendar.columns:
                    dates = calendar['Earnings Date'].tolist()
                elif 'Earnings Date' in calendar.index:
                    dates = [calendar.loc['Earnings Date'].iloc[0]]
                else:
                    dates = []
            else:
                dates = [calendar.get('Earnings Date')] if calendar.get('Earnings Date') else []
            
            return [d for d in dates if isinstance(d, datetime)]
    except Exception:
        pass
    
    # Fallback: try earnings_dates attribute
    try:
        earnings = stock.earnings_dates
        if earnings is not None and not earnings.empty:
            return earnings.index.tolist()[:4]  # Next 4 dates
    except Exception:
        pass
    
    return []


def _get_dividend_dates(stock: yf.Ticker) -> List[datetime]:
    """Extract upcoming ex-dividend dates"""
    try:
        calendar = stock.calendar
        if calendar is not None:
            if isinstance(calendar, pd.DataFrame) and 'Ex-Dividend Date' in calendar.columns:
                date = calendar['Ex-Dividend Date'].iloc[0]
                return [date] if isinstance(date, datetime) else []
            elif isinstance(calendar, pd.Series) and 'Ex-Dividend Date' in calendar:
                date = calendar['Ex-Dividend Date']
                return [date] if isinstance(date, datetime) else []
    except Exception:
        pass
    return []


def _calculate_atm_spread(atm_call: pd.DataFrame, atm_put: pd.DataFrame, 
                          spot_price: float) -> float:
    """Calculate average bid-ask spread as % of mid price"""
    spreads = []
    
    for df in [atm_call, atm_put]:
        if not df.empty:
            bid = df['bid'].iloc[0]
            ask = df['ask'].iloc[0]
            if bid > 0 and ask > 0:
                mid = (bid + ask) / 2
                spread_pct = (ask - bid) / mid * 100
                spreads.append(spread_pct)
    
    return np.mean(spreads) if spreads else np.nan
