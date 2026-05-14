#!/usr/bin/env python3
"""CLI script to train all ML models.

Usage:
    python -m forex_ai_system.scripts.train_models
    python -m forex_ai_system.scripts.train_models --force
    python -m forex_ai_system.scripts.train_models --symbols EURUSD,GBPUSD
    python -m forex_ai_system.scripts.train_models --lstm-epochs 50
    python -m forex_ai_system.scripts.train_models --force --symbols XAUUSD
"""

import argparse
import sys

from loguru import logger


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train AI Forex Trading Models")
    parser.add_argument(
        "--force", "-f",
        action="store_true",
        help="Force retrain even if models already exist",
    )
    parser.add_argument(
        "--symbols", "-s",
        type=str,
        default=None,
        help="Comma-separated list of symbols to train on (default: all)",
    )
    parser.add_argument(
        "--lstm-epochs",
        type=int,
        default=30,
        help="Max epochs for LSTM training (default: 30)",
    )
    return parser.parse_args()


async def main():
    args = parse_args()

    symbols = None
    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",")]

    logger.info("=" * 60)
    logger.info(
        f"MODEL TRAINING — force={args.force}, "
        f"symbols={symbols or 'all'}, "
        f"lstm_epochs={args.lstm_epochs}"
    )
    logger.info("=" * 60)

    from forex_ai_system.ai_engine.trainer import ModelTrainer

    trainer = ModelTrainer(symbols=symbols)
    metrics = await trainer.train_all(lstm_epochs=args.lstm_epochs, force_retrain=args.force)

    print()
    print("=" * 60)
    print("TRAINING COMPLETE")
    print("=" * 60)
    print(f"  Duration:     {metrics.duration_seconds:.1f}s")
    print(f"  Datasets:     {len(metrics.symbols_trained)}")

    lstm = metrics.lstm_metrics
    if "error" in lstm:
        print(f"  LSTM:         FAILED — {lstm['error']}")
    elif "status" in lstm:
        print(f"  LSTM:         {lstm['status']}")
    else:
        print(f"  LSTM:         val_loss={lstm.get('final_val_loss', '?'):.6f}, "
              f"epochs={lstm.get('epochs_trained', '?')}")

    ens = metrics.ensemble_metrics
    if "error" in ens:
        print(f"  Ensemble:     FAILED — {ens['error']}")
    elif "status" in ens:
        print(f"  Ensemble:     {ens['status']}")
    else:
        print(f"  Ensemble:     accuracy={ens.get('accuracy', '?'):.4f}, "
              f"F1={ens.get('f1_score', '?'):.4f}, "
              f"AUC={ens.get('roc_auc', '?'):.4f}, "
              f"threshold={ens.get('optimal_threshold', '?'):.2f}, "
              f"neutral={ens.get('neutral_zone_pct', '?'):.0f}%")

    if metrics.feature_importance:
        top5 = dict(list(metrics.feature_importance.items())[:5])
        print(f"  Top features: {top5}")

    if metrics.errors:
        print(f"  Errors:       {len(metrics.errors)}")
        for e in metrics.errors[:3]:
            print(f"    - {e}")

    print(f"  Model dir:    {trainer.data_provider.__class__.__name__}")
    print("=" * 60)

    if "error" in lstm and "error" in ens:
        sys.exit(1)


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
