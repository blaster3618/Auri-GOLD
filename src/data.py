# src/data.py
import asyncio
import random
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, List, Dict

import httpx
import pandas as pd
import yaml
from loguru import logger
from pydantic import BaseModel

from src.utils import AppConfig


# --- Data Models ---

class MarketData(BaseModel):
    symbol: str
    timestamp: datetime
    price: float
    volume: Optional[float] = None

class BarData(BaseModel):
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = None


# --- Abstract Providers ---

class DataProvider(ABC):
    """Abstract base class for all data providers."""
    @abstractmethod
    async def get_latest_price(self, symbol: str) -> Optional[MarketData]:
        """Fetches the latest market price for a symbol."""
        pass

    @abstractmethod
    async def get_historical_data(self, symbol: str, lookback_minutes: int) -> List[BarData]:
        """Fetches historical OHLC data."""
        pass

class FxProvider(ABC):
    """Abstract base class for FX rate providers."""
    @abstractmethod
    async def get_fx_rate(self, base_currency: str, quote_currency: str) -> Optional[float]:
        """Fetches the latest FX rate."""
        pass


# --- Concrete Providers ---

class SimulatedFxProvider(FxProvider):
    """A simulated FX provider for testing and backtesting."""
    def __init__(self, rates: Dict[str, float]):
        self._rates = rates
        logger.info(f"Initialized SimulatedFxProvider with rates: {rates}")

    async def get_fx_rate(self, base_currency: str, quote_currency: str) -> Optional[float]:
        pair = f"{base_currency}/{quote_currency}"
        rate = self._rates.get(pair)
        if rate:
            # Add a small random fluctuation to simulate real market
            rate *= (1 + (random.random() - 0.5) * 0.001)
            logger.debug(f"Fetched simulated FX rate for {pair}: {rate}")
            return rate
        logger.error(f"FX rate for {pair} not found in simulation.")
        return None

class GenericRestFxProvider(FxProvider):
    """An FX provider that fetches rates from a generic REST API."""
    def __init__(self, api_key: str, base_url: str):
        self.api_key = api_key
        self.base_url = base_url
        self.client = httpx.AsyncClient(headers={"Authorization": f"Bearer {self.api_key}"})
        logger.info(f"Initialized GenericRestFxProvider for base URL: {base_url}")

    async def get_fx_rate(self, base_currency: str, quote_currency: str) -> Optional[float]:
        try:
            response = await self.client.get(f"{self.base_url}/latest?base={base_currency}&symbols={quote_currency}")
            response.raise_for_status()
            data = response.json()
            rate = data["rates"][quote_currency]
            logger.info(f"Fetched FX rate for {base_currency}/{quote_currency}: {rate}")
            return float(rate)
        except (httpx.RequestError, KeyError, ValueError) as e:
            logger.error(f"Failed to fetch FX rate from API: {e}")
            return None


class DirectDataProvider(DataProvider):
    """Provides XAU/MYR data directly."""
    def __init__(self, config: dict):
        self.config = config
        logger.info("Initialized DirectDataProvider.")

    async def get_latest_price(self, symbol: str) -> Optional[MarketData]:
        # In a real implementation, this would connect to a WebSocket or REST API
        # Here we simulate it for demonstration purposes.
        price = 570.0 + (random.random() - 0.5) * 5 # Simulate price around 570
        logger.debug(f"Simulating direct price for {symbol}: {price}")
        return MarketData(symbol=symbol, timestamp=datetime.utcnow(), price=price)
        
    async def get_historical_data(self, symbol: str, lookback_minutes: int) -> List[BarData]:
        # Simulate historical data generation
        now = datetime.utcnow()
        bars = []
        price = 570.0
        for i in range(lookback_minutes):
            open_p = price + (random.random() - 0.5)
            close_p = open_p + (random.random() - 0.5)
            high_p = max(open_p, close_p) + random.random()
            low_p = min(open_p, close_p) - random.random()
            bars.append(BarData(
                timestamp=now - pd.Timedelta(minutes=lookback_minutes - i),
                open=open_p, high=high_p, low=low_p, close=close_p
            ))
            price = close_p
        return bars


class IndirectDataProvider(DataProvider):
    """
    Provides XAU/MYR data by fetching XAU/USD and USD/MYR and converting.
    """
    def __init__(self, config: AppConfig, fx_provider: FxProvider):
        self.config = config.data
        self.fx_provider = fx_provider
        self.xau_usd_provider = DirectDataProvider(config.data.direct_provider) # Placeholder
        self.troy_ounce_grams = self.config.conversion['troy_ounce_to_grams']
        logger.info("Initialized IndirectDataProvider.")

    async def get_latest_price(self, symbol: str) -> Optional[MarketData]:
        if symbol != self.config.primary_symbol:
            logger.error(f"Indirect provider only supports {self.config.primary_symbol}")
            return None

        xau_usd_symbol = self.config.secondary_symbols['xau_usd']
        usd_myr_symbol = self.config.secondary_symbols['usd_myr']

        xau_usd_task = self.xau_usd_provider.get_latest_price(xau_usd_symbol)
        usd_myr_task = self.fx_provider.get_fx_rate("USD", "MYR")
        
        xau_usd_data, usd_myr_rate = await asyncio.gather(xau_usd_task, usd_myr_task)

        if xau_usd_data and usd_myr_rate:
            xau_myr_price = (xau_usd_data.price / self.troy_ounce_grams) * usd_myr_rate
            logger.info(
                f"Calculated indirect XAU/MYR: "
                f"({xau_usd_data.price} USD/oz / {self.troy_ounce_grams} g/oz) * {usd_myr_rate} USD/MYR "
                f"= {xau_myr_price:.2f} MYR/g"
            )
            return MarketData(
                symbol=self.config.primary_symbol,
                timestamp=datetime.utcnow(),
                price=xau_myr_price,
            )
        logger.error("Failed to calculate indirect price due to missing data.")
        return None

    async def get_historical_data(self, symbol: str, lookback_minutes: int) -> List[BarData]:
        # This is complex to implement correctly as it requires synchronized historical
        # data for XAU/USD and USD/MYR. For now, we return simulated data.
        logger.warning("Historical data for indirect provider is simulated.")
        provider = DirectDataProvider({}) # Use simulation
        return await provider.get_historical_data(symbol, lookback_minutes)


# --- Resampler ---

class Resampler:
    """Resamples tick data into OHLC bars."""
    def __init__(self, timeframe_minutes: int = 1):
        self.timeframe = pd.Timedelta(minutes=timeframe_minutes)
        self.ticks = []
        logger.info(f"Initialized Resampler for {timeframe_minutes}-minute bars.")

    def add_tick(self, tick: MarketData) -> Optional[BarData]:
        """Adds a new tick and returns a new bar if the timeframe is complete."""
        self.ticks.append(tick)
        
        if not self.ticks:
            return None

        current_bar_start_time = pd.to_datetime(self.ticks[0].timestamp).floor(self.timeframe)
        
        # Check if the latest tick belongs to the next bar
        if pd.to_datetime(tick.timestamp) >= current_bar_start_time + self.timeframe:
            bar_ticks = [t for t in self.ticks if pd.to_datetime(t.timestamp) < current_bar_start_time + self.timeframe]
            
            if not bar_ticks:
                self.ticks = [t for t in self.ticks if pd.to_datetime(t.timestamp) >= current_bar_start_time + self.timeframe]
                return None

            df = pd.DataFrame([t.dict() for t in bar_ticks])
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df.set_index('timestamp', inplace=True)
            
            ohlc = df['price'].resample('1T').ohlc().iloc[0]
            
            bar = BarData(
                timestamp=ohlc.name.to_pydatetime(),
                open=ohlc['open'],
                high=ohlc['high'],
                low=ohlc['low'],
                close=ohlc['close']
            )

            # Keep ticks that are for the new bar
            self.ticks = [t for t in self.ticks if pd.to_datetime(t.timestamp) >= current_bar_start_time + self.timeframe]
            
            logger.debug(f"New bar created: {bar}")
            return bar
        
        return None

# --- Factory Function ---

def get_data_provider(config: AppConfig) -> DataProvider:
    """Factory function to get the appropriate data provider."""
    source_type = config.data.source_type
    logger.info(f"Selected data source type: '{source_type}'")

    if source_type == 'direct':
        return DirectDataProvider(config.data.direct_provider)
    elif source_type == 'indirect':
        # In a real app, you might have different FX provider types
        fx_provider = SimulatedFxProvider({"USD/MYR": 4.75}) # Placeholder
        # fx_provider = GenericRestFxProvider(config.data.fx_provider['api_key'], config.data.fx_provider['api_base'])
        return IndirectDataProvider(config, fx_provider)
    else:
        raise ValueError(f"Unsupported data source type: {source_type}")

if __name__ == '__main__':
    # Example usage
    async def main():
        config = AppConfig.parse_obj(yaml.safe_load(open("config.yaml")))

        # --- Test Direct Provider ---
        print("--- Testing Direct Provider ---")
        direct_provider = get_data_provider(config)
        price = await direct_provider.get_latest_price("XAU/MYR")
        if price:
            print(f"Latest Direct Price: {price.price:.2f} MYR/g at {price.timestamp}")
        
        # --- Test Indirect Provider ---
        print("\n--- Testing Indirect Provider ---")
        config.data.source_type = 'indirect'
        indirect_provider = get_data_provider(config)
        price = await indirect_provider.get_latest_price("XAU/MYR")
        if price:
            print(f"Latest Indirect Price: {price.price:.2f} MYR/g at {price.timestamp}")
            
        # --- Test Resampler ---
        print("\n--- Testing Resampler ---")
        resampler = Resampler()
        for i in range(120):
            tick_price = 570.0 + (i/100.0)
            tick = MarketData(symbol="XAU/MYR", timestamp=datetime.utcnow(), price=tick_price)
            bar = resampler.add_tick(tick)
            if bar:
                print(f"New Bar! {bar.timestamp} O:{bar.open} H:{bar.high} L:{bar.low} C:{bar.close}")
            await asyncio.sleep(0.5)

    asyncio.run(main())
