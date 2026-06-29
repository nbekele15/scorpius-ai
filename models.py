from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class StockData(BaseModel):
    """Raw market data for a single ticker."""
    ticker: str
    price: float
    volume: int
    fifty_two_week_high: float
    fifty_two_week_low: float
    market_cap: Optional[float] = None


class MarketAnalysis(BaseModel):
    """Claude's analysis of a stock based on market data."""
    ticker: str
    summary: str
    key_observations: list[str]
    timestamp: datetime