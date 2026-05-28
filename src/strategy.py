# src/strategy.py
from datetime import datetime
from typing import List, Optional
from enum import Enum

from loguru import logger
from pydantic import BaseModel, Field

from src.utils import AppConfig
from src.data import BarData
from src.broker import Order, Position

class TradeState(Enum):
    """Represents the current state of the strategy."""
    SEARCHING = "SEARCHING"
    ENTERING = "ENTERING"
    IN_POSITION = "IN_POSITION"
    EXITING = "EXITING"

class Trade(BaseModel):
    """Represents an active trade with multiple tranches."""
    id: str
    symbol: str
    tranches: List[Order] = Field(default_factory=list)
    average_entry: float = 0.0
    total_quantity: float = 0.0
    
    stop_loss_price: float
    
    tp1_price: float
    tp1_quantity_sold: float = 0.0
    
    tp2_price_low: float
    tp2_price_high: float
    tp2_quantity_sold: float = 0.0

    is_trailing: bool = False
    trail_stop_floor: float
    
    def update_average_entry(self):
        if not self.tranches:
            return
        total_cost = sum(o.filled_price * o.quantity for o in self.tranches)
        self.total_quantity = sum(o.quantity for o in self.tranches)
        self.average_entry = total_cost / self.total_quantity if self.total_quantity > 0 else 0


class TradingStrategy:
    """
    Implements the low-price ladder trading logic.
    """
    def __init__(self, config: AppConfig):
        self.config = config.strategy
        self.data_config = config.data
        self.state = TradeState.SEARCHING
        self.history: List[BarData] = []
        self.active_trade: Optional[Trade] = None
        logger.info("TradingStrategy initialized.")

    def add_bar(self, bar: BarData) -> List[Order]:
        """Processes a new bar and returns a list of orders to be executed."""
        self.history.append(bar)
        if len(self.history) > 100:  # Keep history size manageable
            self.history.pop(0)
            
        if self.state == TradeState.SEARCHING:
            return self._check_entry_signal(bar)
        elif self.state == TradeState.IN_POSITION:
            return self._manage_position(bar)
        
        return []

    def _check_entry_signal(self, current_bar: BarData) -> List[Order]:
        """Checks for the stabilization pattern in the buy zone."""
        if len(self.history) < 3:
            return []

        price = current_bar.close
        if not (self.config.buy_zone_low <= price <= self.config.buy_zone_high):
            return []

        logger.debug(f"Price {price} is in the buy zone. Checking for stabilization...")

        prev_bar = self.history[-2]
        prev_prev_bar = self.history[-3]

        # Condition 1: Two consecutive closes above prior low
        two_closes_higher = (prev_bar.close > prev_prev_bar.low and 
                             current_bar.close > prev_bar.low)
                             
        # Condition 2: Long lower wick then a higher close
        wick_range = prev_bar.high - prev_bar.low
        lower_wick = prev_bar.open - prev_bar.low if prev_bar.close >= prev_bar.open else prev_bar.close - prev_bar.low
        long_wick = wick_range > 0 and (lower_wick / wick_range) >= self.config.stabilization_wick_ratio
        reversal_confirmation = long_wick and current_bar.close > prev_bar.close

        if two_closes_higher or reversal_confirmation:
            logger.success(f"Stabilization signal found at price {price}. Preparing to enter.")
            self.state = TradeState.ENTERING
            return self._create_ladder_orders(price)
        
        return []

    def _create_ladder_orders(self, entry_price: float) -> List[Order]:
        """Creates laddered limit buy orders."""
        orders = []
        
        # This is where you would calculate the total size based on risk
        # For simplicity, we'll use a fixed quantity per tranche for now.
        # The PortfolioManager will determine the actual size.
        placeholder_quantity = 0.0
        
        stop_loss_price = self.config.hard_stop_price
        if self.config.stop_loss_type == 'soft':
            # For soft stops, the SL price is relative to the *average* entry,
            # which we don't know yet. We'll set it based on the first tranche
            # and adjust later.
            stop_loss_price = entry_price - self.config.soft_stop_offset_myr

        self.active_trade = Trade(
            id=f"trade_{datetime.utcnow().timestamp()}",
            symbol=self.data_config.primary_symbol,
            stop_loss_price=stop_loss_price,
            tp1_price=self.config.take_profit['tp1_price'],
            tp2_price_low=self.config.take_profit['tp2_low'],
            tp2_price_high=self.config.take_profit['tp2_high'],
            trail_stop_floor=self.config.take_profit['trailing_stop_floor']
        )
        
        for i in range(self.config.max_tranches):
            price = entry_price - (i * self.config.tranche_spacing_myr)
            if price > stop_loss_price:
                orders.append(Order(
                    symbol=self.data_config.primary_symbol,
                    side='buy',
                    type='limit',
                    quantity=placeholder_quantity,
                    price=price
                ))
        
        logger.info(f"Created {len(orders)} laddered buy orders.")
        self.state = TradeState.ENTERING
        return orders
        
    def on_order_fill(self, filled_order: Order):
        """Callback when an order is filled, to update trade state."""
        if self.active_trade and filled_order.side == 'buy':
            self.active_trade.tranches.append(filled_order)
            self.active_trade.update_average_entry()
            
            # If using a soft stop, update it based on the new average entry
            if self.config.stop_loss_type == 'soft':
                new_stop = self.active_trade.average_entry - self.config.soft_stop_offset_myr
                self.active_trade.stop_loss_price = new_stop
                logger.info(f"Trade entry updated. New avg price: {self.active_trade.average_entry:.2f}, "
                            f"New soft stop: {new_stop:.2f}")
            self.state = TradeState.IN_POSITION

    def _manage_position(self, current_bar: BarData) -> List[Order]:
        """Manages an open position, checking for stop-loss or take-profit."""
        if not self.active_trade or self.active_trade.total_quantity == 0:
            self.state = TradeState.SEARCHING
            return []

        price = current_bar.close
        trade = self.active_trade
        orders = []
        remaining_quantity = max(
            trade.total_quantity - trade.tp1_quantity_sold - trade.tp2_quantity_sold,
            0.0,
        )

        # 1. Check Stop Loss
        if price <= trade.stop_loss_price:
            logger.warning(f"Stop loss triggered at {price:.2f} (Stop: {trade.stop_loss_price:.2f}). Closing position.")
            orders.append(Order(symbol=trade.symbol, side='sell', type='market', quantity=remaining_quantity))
            self.active_trade = None
            self.state = TradeState.SEARCHING
            return orders

        # 2. Check Take Profit 1
        if trade.tp1_quantity_sold == 0 and price >= trade.tp1_price:
            quantity_to_sell = trade.total_quantity * self.config.take_profit['tp1_sell_pct']
            orders.append(Order(symbol=trade.symbol, side='sell', type='limit', price=trade.tp1_price, quantity=quantity_to_sell))
            trade.tp1_quantity_sold = quantity_to_sell
            logger.success(f"TP1 hit at {price:.2f}. Selling {quantity_to_sell:.2f} units.")
        
        # 3. Check Take Profit 2
        if trade.tp2_quantity_sold == 0 and trade.tp2_price_low <= price <= trade.tp2_price_high:
            remaining_qty = max(trade.total_quantity - trade.tp1_quantity_sold, 0.0)
            # Sell most, but not all. Let's say 80% of what's left.
            quantity_to_sell = remaining_qty * 0.8 
            orders.append(Order(symbol=trade.symbol, side='sell', type='market', quantity=quantity_to_sell))
            trade.tp2_quantity_sold = quantity_to_sell
            logger.success(f"TP2 zone hit at {price:.2f}. Selling {quantity_to_sell:.2f} units.")

        # 4. Check for Breakout and Trailing Stop
        if price > self.config.take_profit['breakout_level']:
            if not trade.is_trailing:
                logger.info(f"Breakout confirmed above {self.config.take_profit['breakout_level']}. Activating trailing stop.")
                trade.is_trailing = True
            # Update the stop loss to the trailing floor if it's higher
            if trade.stop_loss_price < trade.trail_stop_floor:
                trade.stop_loss_price = trade.trail_stop_floor
                logger.info(f"Trailing stop activated. New stop loss floor: {trade.stop_loss_price:.2f}")

        # If all TPs are done, or what's left is negligible, close the trade.
        if (trade.total_quantity - trade.tp1_quantity_sold - trade.tp2_quantity_sold) < 0.01:
             self.active_trade = None
             self.state = TradeState.SEARCHING

        return orders
