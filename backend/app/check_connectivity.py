"""CLI helper to test real model connectivity from the terminal."""

import argparse
import asyncio
import json

from app.adapters.registry import AdapterRegistry
from app.core.config import ModelSlotName, get_settings


async def _run(slot: ModelSlotName | None, prompt: str) -> int:
    registry = AdapterRegistry(get_settings())
    results = await registry.test_connectivity(slot=slot, prompt=prompt)
    payload = [item.model_dump(mode="json") for item in results]
    print(json.dumps(payload, indent=2))
    any_connected = any(item.reachable for item in results)
    return 0 if any_connected else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe NeuroRoute model slot connectivity.")
    parser.add_argument(
        "--slot",
        choices=["lightweight", "advanced", "vision", "verifier"],
        default=None,
        help="Optional single model slot to probe.",
    )
    parser.add_argument(
        "--prompt",
        default="Reply with OK.",
        help="Short probe prompt sent to configured endpoints.",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run(args.slot, args.prompt)))


if __name__ == "__main__":
    main()
