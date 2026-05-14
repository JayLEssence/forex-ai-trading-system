def __getattr__(name):
    import importlib
    module_map = {
        "DataCollector": "forex_ai_system.learning.data_collector",
        "DriftDetector": "forex_ai_system.learning.drift_detector",
        "OnlineLearner": "forex_ai_system.learning.online_learner",
        "ModelRegistry": "forex_ai_system.learning.model_registry",
        "ABEvaluator": "forex_ai_system.learning.ab_evaluator",
        "LearningScheduler": "forex_ai_system.learning.scheduler",
    }
    if name in module_map:
        module = importlib.import_module(module_map[name])
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "DataCollector",
    "DriftDetector",
    "OnlineLearner",
    "ModelRegistry",
    "ABEvaluator",
    "LearningScheduler",
]
