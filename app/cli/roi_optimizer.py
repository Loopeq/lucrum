from __future__ import annotations

import argparse
import json
import sys

from app.infrastructure.network.proxy import setup_proxies
from app.service.market.optimizer import build_result_payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Find best buy/sell paths for CS2 skins")
    parser.add_argument("budget", type=float)
    parser.add_argument("--currency", default=None)
    parser.add_argument("--min-roi", type=float, default=None)
    parser.add_argument("--min-price", type=float, default=None)
    parser.add_argument("--pretty", action="store_true")
    args = parser.parse_args()

    setup_proxies()

    try:
        payload = build_result_payload(
            budget=args.budget,
            currency=args.currency,
            min_roi=args.min_roi,
            min_price=args.min_price,
        )
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))
        return 1

    print(json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
