def __getattr__(name):
    import importlib
    module_map = {
        "MarketCalendar": "forex_ai_system.production.market_calendar",
        "BrokerFailover": "forex_ai_system.production.broker_failover",
        "DataQualityMonitor": "forex_ai_system.production.data_quality",
        "GracefulDegradation": "forex_ai_system.production.graceful_degradation",
    }
    if name in module_map:
        module = importlib.import_module(module_map[name])
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "MarketCalendar",
    "BrokerFailover",
    "DataQualityMonitor",
    "GracefulDegradation",
]
