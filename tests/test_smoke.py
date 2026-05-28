# tests/test_smoke.py

import unittest
import asyncio
from pathlib import Path

from src.utils import get_config
from src.broker import get_broker
from src.broker import Order
from src.data import get_data_provider
from src.portfolio import PortfolioManager
from src.risk import RiskManager
from src.strategy import TradingStrategy

class TestSmoke(unittest.TestCase):

    def setUp(self):
        """Set up a dummy config and test data for all tests."""
        # Create a dummy config for testing if it doesn't exist
        self.config_path = "test_config.yaml"
        if not Path(self.config_path).exists():
            with open("config.yaml", "r") as f:
                content = f.read()
            with open(self.config_path, "w") as f:
                f.write(content)
        
        get_config.cache_clear()
        self.config = get_config(self.config_path)
        self.config.broker.type = 'paper' # Ensure paper broker for tests
        self.config.data.source_type = 'direct' # Ensure direct provider

    def test_01_config_loading(self):
        """Test that the configuration loads without errors."""
        self.assertIsNotNone(self.config)
        self.assertIsNotNone(self.config.strategy)
        self.assertEqual(self.config.broker.type, 'paper')
        
    def test_02_component_initialization(self):
        """Test that all major components can be initialized."""
        try:
            broker = get_broker(self.config)
            data_provider = get_data_provider(self.config)
            portfolio_manager = PortfolioManager(self.config, broker)
            risk_manager = RiskManager(self.config, broker)
            strategy = TradingStrategy(self.config)
            
            self.assertIsNotNone(broker)
            self.assertIsNotNone(data_provider)
            self.assertIsNotNone(portfolio_manager)
            self.assertIsNotNone(risk_manager)
            self.assertIsNotNone(strategy)
            
        except Exception as e:
            self.fail(f"Component initialization failed: {e}")

    def test_03_async_data_fetch(self):
        """Test a basic async operation like fetching data."""
        async def run_test():
            data_provider = get_data_provider(self.config)
            price = await data_provider.get_latest_price(self.config.data.primary_symbol)
            self.assertIsNotNone(price)
            self.assertIsInstance(price.price, float)
            self.assertGreater(price.price, 0)
        
        asyncio.run(run_test())

    def test_04_initial_risk_check(self):
        """Test the initial risk check."""
        async def run_test():
            broker = get_broker(self.config)
            risk_manager = RiskManager(self.config, broker)
            is_allowed = await risk_manager.is_trade_allowed()
            self.assertTrue(is_allowed)
            
        asyncio.run(run_test())

    def test_05_paper_broker_simulates_fill(self):
        """Paper broker should return complete fill details in dry-run mode."""
        async def run_test():
            broker = get_broker(self.config)
            order = Order(
                symbol=self.config.data.primary_symbol,
                side="buy",
                type="limit",
                quantity=1,
                price=570.0,
            )
            filled = await broker.place_order(order)
            self.assertEqual(filled.status, "filled")
            self.assertIsNotNone(filled.filled_price)
            self.assertGreater(filled.filled_price, 0)

        asyncio.run(run_test())

if __name__ == "__main__":
    unittest.main()
