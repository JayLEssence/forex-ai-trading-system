from __future__ import annotations

from typing import Any


class ForexAISystemError(Exception):
    """Base exception for all Forex AI System errors."""

    def __init__(self, message: str = "", code: str = "UNKNOWN", details: dict[str, Any] | None = None):
        self.message = message
        self.code = code
        self.details = details or {}
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "error": self.__class__.__name__,
            "code": self.code,
            "message": self.message,
            "details": self.details,
        }


class ConfigurationError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="CONFIGURATION_ERROR", details=details)


class AuthenticationError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="AUTHENTICATION_ERROR", details=details)


class DatabaseError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="DATABASE_ERROR", details=details)


class DatabaseConnectionError(DatabaseError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message or "Database connection failed", code="DATABASE_CONNECTION_ERROR", details=details)


class BrokerError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="BROKER_ERROR", details=details)


class BrokerConnectionError(BrokerError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message or "Broker connection failed", code="BROKER_CONNECTION_ERROR", details=details)


class TradeExecutionError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="TRADE_EXECUTION_ERROR", details=details)


class SignalGenerationError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="SIGNAL_GENERATION_ERROR", details=details)


class ValidationError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="VALIDATION_ERROR", details=details)


class RiskLimitExceededError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="RISK_LIMIT_EXCEEDED", details=details)


class DataQualityError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="DATA_QUALITY_ERROR", details=details)


class ComponentUnavailableError(ForexAISystemError):
    def __init__(self, component: str = "", message: str = "", details: dict[str, Any] | None = None):
        super().__init__(
            message or f"Component '{component}' is unavailable",
            code="COMPONENT_UNAVAILABLE",
            details={"component": component, **(details or {})},
        )


class CacheError(ForexAISystemError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message, code="CACHE_ERROR", details=details)


class RedisUnavailableError(CacheError):
    def __init__(self, message: str = "", details: dict[str, Any] | None = None):
        super().__init__(message or "Redis is unavailable", code="REDIS_UNAVAILABLE", details=details)


__all__ = [
    "ForexAISystemError",
    "ConfigurationError",
    "AuthenticationError",
    "DatabaseError",
    "DatabaseConnectionError",
    "BrokerError",
    "BrokerConnectionError",
    "TradeExecutionError",
    "SignalGenerationError",
    "ValidationError",
    "RiskLimitExceededError",
    "DataQualityError",
    "ComponentUnavailableError",
    "CacheError",
    "RedisUnavailableError",
]
