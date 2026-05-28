# src/broker.py

import asyncio
import random
import uuid
from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional, Dict

import httpx
from loguru import logger
from pydantic import BaseModel, Field

from src.utils import AppConfig, BrokerConfig, get_config


# --- Broker Data Models ---

class Order(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    symbol: str
    side: str  # 'buy' or 'sell'
    type: str  # 'market', 'limit'
    quantity: float
    price: Optional[float] = None
    status: str = 'pending'  # 'pending', 'filled', 'cancelled', 'rejected'
    created_at: datetime = Field(default_factory=datetime.utcnow)
    filled_at: Optional[datetime] = None
    filled_price: Optional[float] = None
    fee: float = 0.0

class Position(BaseModel):
    symbol: str
    quantity: float
    average_entry_price: float
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0

class Account:
    def __init__(self, initial_equity: float):
        self.balance = initial_equity
        self.equity = initial_equity
        self.positions: Dict[str, Position] = {}
        self.open_orders: List[Order] = []
        self.order_history: List[Order] = []
        self.daily_realized_pnl = 0.0

    def update_pnl(self, current_prices: Dict[str, float]):
        """Updates equity and unrealized P&L based on current market prices."""
        unrealized_pnl = 0.0
        for symbol, pos in self.positions.items():
            if pos.quantity == 0:
                continue
            market_price = current_prices.get(symbol, pos.average_entry_price)
            pos.unrealized_pnl = (market_price - pos.average_entry_price) * pos.quantity
            unrealized_pnl += pos.unrealized_pnl
        
        self.equity = self.balance + unrealized_pnl

# --- Abstract Broker ---

class Broker(ABC):
    @abstractmethod
    async def get_account_summary(self) -> Account:
        pass

    @abstractmethod
    async def place_order(self, order: Order) -> Order:
        pass

    @abstractmethod
    async def cancel_order(self, order_id: str) -> bool:
        pass

    @abstractmethod
    async def get_open_orders(self) -> List[Order]:
        pass

    @abstractmethod
    async def get_position(self, symbol: str) -> Optional[Position]:
        pass
        
    @abstractmethod
    async def place_oco_order(self, base_order: Order, stop_loss_price: float, take_profit_price: float):
        """Places a One-Cancels-Other order, often emulated."""
        pass

# --- Concrete Brokers ---

class PaperBroker(Broker):
    """A simulated broker for paper trading and backtesting."""
    def __init__(self, config: AppConfig):
        self.account = Account(config.portfolio.initial_equity)
        self.backtest_config = config.backtest
        self.dry_run = config.broker.dry_run
        logger.info(f"Initialized PaperBroker with initial equity: {self.account.equity:.2f} MYR")
        if self.dry_run:
            logger.warning("PaperBroker is in DRY RUN mode. No orders will be executed.")

    async def get_account_summary(self) -> Account:
        return self.account

    async def place_order(self, order: Order) -> Order:
        logger.info(f"Received order: {order.side.upper()} {order.quantity} {order.symbol} @ {order.price or 'MARKET'}")

        if order.side == 'sell':
            position = self.account.positions.get(order.symbol)
            if not position or position.quantity <= 0:
                order.status = 'rejected'
                logger.warning(f"Rejected sell order {order.id}; no open position for {order.symbol}.")
                return order
            if order.quantity > position.quantity:
                logger.warning(
                    f"Sell order {order.id} quantity ({order.quantity}) exceeds position "
                    f"({position.quantity}). Capping to available quantity."
                )
                order.quantity = position.quantity

        # In a real paper broker, you'd simulate fills based on market data
        # For simplicity here, we assume immediate fills at the requested price
        order.status = 'filled'
        order.filled_at = datetime.utcnow()
        order.filled_price = order.price or self._get_simulated_market_price(order.symbol)
        order.fee = 0.0 if self.dry_run else self.backtest_config.fee_per_trade_myr
        
        self.account.balance -= order.fee
        self._update_position(order)
        
        self.account.order_history.append(order)
        mode = "simulated" if self.dry_run else "filled"
        logger.success(f"Order {mode}: {order.side} {order.quantity} {order.symbol} @ {order.filled_price:.2f}")
        return order

    async def cancel_order(self, order_id: str) -> bool:
        order = next((o for o in self.account.open_orders if o.id == order_id), None)
        if order:
            order.status = 'cancelled'
            self.account.open_orders.remove(order)
            logger.info(f"Order {order_id} cancelled.")
            return True
        logger.warning(f"Order {order_id} not found for cancellation.")
        return False

    async def get_open_orders(self) -> List[Order]:
        return self.account.open_orders

    async def get_position(self, symbol: str) -> Optional[Position]:
        return self.account.positions.get(symbol)

    async def place_oco_order(self, base_order: Order, stop_loss_price: float, take_profit_price: float):
        # OCO is complex; in a simple simulation, we can place two separate orders
        # and manage them in the main trading loop.
        logger.warning("OCO orders are emulated by the trading loop, not the paper broker.")
        # In a real implementation, you might create linked orders.
        # For now, we just execute the base order.
        return await self.place_order(base_order)

    def _update_position(self, filled_order: Order):
        symbol = filled_order.symbol
        pos = self.account.positions.get(symbol)

        if filled_order.side == 'sell' and (not pos or pos.quantity <= 0):
            logger.warning(f"Cannot close {symbol}; no open position exists.")
            return

        if not pos or pos.quantity == 0:
            # Open a new position
            self.account.positions[symbol] = Position(
                symbol=symbol,
                quantity=filled_order.quantity,
                average_entry_price=filled_order.filled_price
            )
        else:
            # Adjust an existing position
            if filled_order.side == 'buy':
                new_quantity = pos.quantity + filled_order.quantity
                new_total_cost = (pos.average_entry_price * pos.quantity) + (filled_order.filled_price * filled_order.quantity)
                pos.average_entry_price = new_total_cost / new_quantity
                pos.quantity = new_quantity
            else: # sell
                pnl = (filled_order.filled_price - pos.average_entry_price) * filled_order.quantity
                pos.realized_pnl += pnl
                self.account.balance += pnl
                self.account.daily_realized_pnl += pnl
                pos.quantity -= filled_order.quantity
                if pos.quantity == 0:
                    pos.average_entry_price = 0

    def _get_simulated_market_price(self, symbol: str) -> float:
        # In a real backtest, this would come from the data feed
        return 570.0 + random.uniform(-1, 1)

    def update_market_price(self, symbol: str, price: float):
        """Used by the backtester/live loop to update prices for P&L calc."""
        self.account.update_pnl({symbol: price})

class GenericRestBroker(Broker):
    """Placeholder for a real broker using a REST API."""
    def __init__(self, config: BrokerConfig):
        self.config = config
        self.client = httpx.AsyncClient(
            base_url=config.api_base,
            headers={
                "X-API-KEY": config.api_key,
                "X-API-SECRET": config.api_secret,
            }
        )
        logger.info(f"Initialized GenericRestBroker for {config.api_base}")
        if config.dry_run:
            logger.warning("GenericRestBroker is in DRY RUN mode.")

    async def get_account_summary(self) -> Account:
        raise NotImplementedError("GenericRestBroker is a placeholder.")

    async def place_order(self, order: Order) -> Order:
        logger.info(f"Placing order with real broker: {order.dict()}")
        if self.config.dry_run:
            logger.info("DRY RUN: Order not sent to broker.")
            return order
        raise NotImplementedError("GenericRestBroker is a placeholder.")

    async def cancel_order(self, order_id: str) -> bool:
        raise NotImplementedError("GenericRestBroker is a placeholder.")

    async def get_open_orders(self) -> List[Order]:
        raise NotImplementedError("GenericRestBroker is a placeholder.")
    
    async def get_position(self, symbol: str) -> Optional[Position]:
        raise NotImplementedError("GenericRestBroker is a placeholder.")
        
    async def place_oco_order(self, base_order: Order, stop_loss_price: float, take_profit_price: float):
        raise NotImplementedError("GenericRestBroker is a placeholder.")


# --- Factory Function ---

def get_broker(config: AppConfig) -> Broker:
    """Factory to get the configured broker instance."""
    broker_type = config.broker.type.lower()
    logger.info(f"Selected broker type: '{broker_type}'")
    
    if broker_type == 'paper':
        return PaperBroker(config)
    elif broker_type == 'rest':
        return GenericRestBroker(config.broker)
    else:
        raise ValueError(f"Unsupported broker type: {broker_type}")


if __name__ == '__main__':
    # Example usage
    async def main():
        config = get_config()
        broker = get_broker(config)

        # Get account summary
        summary = await broker.get_account_summary()
        print(f"Initial Equity: {summary.equity:.2f}")

        # Place a buy order
        buy_order = Order(symbol="XAU/MYR", side="buy", type="market", quantity=10)
        filled_buy = await broker.place_order(buy_order)
        print(f"Filled Order: {filled_buy.dict()}")

        # Check position
        pos = await broker.get_position("XAU/MYR")
        if pos:
            print(f"Current Position: {pos.quantity} units @ {pos.average_entry_price:.2f}")
        
        # Update market price and check P&L
        if isinstance(broker, PaperBroker):
            broker.update_market_price("XAU/MYR", 580.0)
            summary = await broker.get_account_summary()
            pos = await broker.get_position("XAU/MYR")
            print(f"Updated Equity: {summary.equity:.2f}, Unrealized P&L: {pos.unrealized_pnl:.2f}")

        # Place a sell order
        sell_order = Order(symbol="XAU/MYR", side="sell", type="market", quantity=5)
        filled_sell = await broker.place_order(sell_order)
        print(f"Filled Order: {filled_sell.dict()}")

        # Final position and summary
        pos = await broker.get_position("XAU/MYR")
        summary = await broker.get_account_summary()
        if pos:
             print(f"Final Position: {pos.quantity} units, Realized P&L: {pos.realized_pnl:.2f}")
        print(f"Final Balance: {summary.balance:.2f}")

    asyncio.run(main())
