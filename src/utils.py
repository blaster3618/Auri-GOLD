# src/utils.py
import logging
import os
import re
import smtplib
import sys
from abc import ABC, abstractmethod
from email.mime.text import MIMEText
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import httpx
import yaml
from loguru import logger
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings


ENV_PATTERN = re.compile(r"\$\{([A-Z0-9_]+)\}")


# --- Pydantic Settings Models ---

class DataConfig(BaseModel):
    source_type: str
    primary_symbol: str
    secondary_symbols: dict
    direct_provider: dict
    fx_provider: dict
    conversion: dict

class BrokerConfig(BaseModel):
    type: str
    api_key: Optional[str] = Field(None, env="BROKER_API_KEY")
    api_secret: Optional[str] = Field(None, env="BROKER_API_SECRET")
    api_base: str
    dry_run: bool

class StrategyConfig(BaseModel):
    buy_zone_low: float
    buy_zone_high: float
    stabilization_wick_ratio: float
    max_tranches: int
    tranche_spacing_myr: float
    stop_loss_type: str
    hard_stop_price: float
    soft_stop_offset_myr: float
    take_profit: dict

class PortfolioConfig(BaseModel):
    initial_equity: float
    max_open_trades: int
    max_units_per_trade: int

class RiskConfig(BaseModel):
    per_trade_risk_pct: float
    daily_risk_cap_pct: float
    daily_circuit_breaker_pct: float

class FiltersConfig(BaseModel):
    quiet_hours: List[str]
    event_calendar_path: str
    pause_before_event_minutes: int
    pause_after_event_minutes: int
    kill_switch: bool

class SystemConfig(BaseModel):
    log_level: str
    log_path: str
    trade_journal_path: str
    alerts: dict

class BacktestConfig(BaseModel):
    data_path: str
    spread_myr: float
    slippage_pct: float
    fee_per_trade_myr: float
    output_path: str

class AppConfig(BaseSettings):
    data: DataConfig
    broker: BrokerConfig
    strategy: StrategyConfig
    portfolio: PortfolioConfig
    risk: RiskConfig
    filters: FiltersConfig
    system: SystemConfig
    backtest: BacktestConfig

    class Config:
        env_file = '.env'
        env_file_encoding = 'utf-8'

@lru_cache()
def get_config(config_path: str = "config.yaml") -> AppConfig:
    """Loads configuration from a YAML file and environment variables."""
    with open(config_path, "r", encoding="utf-8") as f:
        config_data = yaml.safe_load(f)
    return AppConfig(**_resolve_env_placeholders(config_data))


def _resolve_env_placeholders(value):
    """Recursively replaces ${VAR_NAME} strings with environment values."""
    if isinstance(value, dict):
        return {key: _resolve_env_placeholders(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve_env_placeholders(item) for item in value]
    if isinstance(value, str):
        return ENV_PATTERN.sub(lambda match: os.getenv(match.group(1), ""), value)
    return value

# --- Logging Setup ---

def setup_logging(config: SystemConfig):
    """Configures the logger."""
    logger.remove()
    logger.add(
        sys.stderr,
        level=config.log_level.upper(),
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
    )
    Path(config.log_path).parent.mkdir(parents=True, exist_ok=True)
    logger.add(config.log_path, rotation="10 MB", level=config.log_level.upper())
    logger.info("Logging configured.")


# --- Alerting System ---

class AlertProvider(ABC):
    @abstractmethod
    def send(self, message: str, subject: str = "Trading Bot Alert"):
        """Sends an alert."""
        pass

class TelegramAlertProvider(AlertProvider):
    def __init__(self, token: str, chat_id: str):
        self.token = token
        self.chat_id = chat_id
        self.api_url = f"https://api.telegram.org/bot{self.token}/sendMessage"

    def send(self, message: str, subject: str = "Trading Bot Alert"):
        try:
            response = httpx.post(
                self.api_url,
                json={"chat_id": self.chat_id, "text": f"*{subject}*\n\n{message}", "parse_mode": "Markdown"},
                timeout=10,
            )
            response.raise_for_status()
            logger.info("Telegram alert sent successfully.")
        except (httpx.RequestError, httpx.HTTPStatusError) as e:
            logger.error(f"Failed to send Telegram alert: {e}")

class EmailAlertProvider(AlertProvider):
    def __init__(self, smtp_server: str, port: int, user: str, password: str, recipient: str):
        self.smtp_server = smtp_server
        self.port = port
        self.user = user
        self.password = password
        self.recipient = recipient

    def send(self, message: str, subject: str = "Trading Bot Alert"):
        msg = MIMEText(message)
        msg["Subject"] = subject
        msg["From"] = self.user
        msg["To"] = self.recipient
        try:
            with smtplib.SMTP(self.smtp_server, self.port) as server:
                server.starttls()
                server.login(self.user, self.password)
                server.sendmail(self.user, [self.recipient], msg.as_string())
                logger.info("Email alert sent successfully.")
        except Exception as e:
            logger.error(f"Failed to send email alert: {e}")

class NoAlertProvider(AlertProvider):
    def send(self, message: str, subject: str = "Trading Bot Alert"):
        logger.debug(f"Alert (not sent): {subject} - {message}")

def get_alert_provider(config: dict) -> AlertProvider:
    """Factory function for creating an alert provider."""
    provider_type = config.get("provider", "none").lower()
    if provider_type == "telegram":
        return TelegramAlertProvider(
            token=config["telegram"]["bot_token"],
            chat_id=config["telegram"]["chat_id"],
        )
    if provider_type == "email":
        return EmailAlertProvider(
            smtp_server=config["email"]["smtp_server"],
            port=config["email"]["smtp_port"],
            user=config["email"]["smtp_user"],
            password=config["email"]["smtp_password"],
            recipient=config["email"]["recipient_email"],
        )
    return NoAlertProvider()

# --- Time and Event Handling ---
# Stubs for now, to be implemented
def is_market_open(quiet_hours_config: List[str]) -> bool:
    # TODO: Implement logic to check if current time is within quiet hours
    return True

def is_event_imminent(event_calendar_path: str, pause_before: int) -> bool:
    # TODO: Implement logic to check for upcoming economic events
    return False

def get_trade_journal(path: str) -> logging.Logger:
    """Creates a dedicated logger for structured trade journaling."""
    journal = logging.getLogger('trade_journal')
    journal.propagate = False
    for handler in journal.handlers[:]:
        journal.removeHandler(handler)
        
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(path, encoding="utf-8")
    formatter = logging.Formatter('%(asctime)s|%(message)s')
    fh.setFormatter(formatter)
    journal.addHandler(fh)
    journal.setLevel(logging.INFO)
    return journal

if __name__ == '__main__':
    # Example usage
    config = get_config()
    setup_logging(config.system)
    
    logger.info("Configuration loaded successfully.")
    logger.debug(config.dict())

    alert_provider = get_alert_provider(config.system.alerts)
    alert_provider.send("This is a test alert from the trading bot.", "Test Alert")
