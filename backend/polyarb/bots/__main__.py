"""Run a bot: python -m polyarb.bots {discovery|updater|archiver|finder}"""

import asyncio
import logging
import sys

from ..config import get_settings
from .archiver import ArchiverBot
from .discovery import DiscoveryBot
from .finder import FinderBot
from .updater import UpdaterBot

BOTS = {"discovery": DiscoveryBot, "updater": UpdaterBot, "archiver": ArchiverBot, "finder": FinderBot}


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in BOTS:
        sys.exit(f"usage: python -m polyarb.bots {{{'|'.join(BOTS)}}}")
    logging.basicConfig(
        level=get_settings().log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(BOTS[sys.argv[1]]().main())


if __name__ == "__main__":
    main()
