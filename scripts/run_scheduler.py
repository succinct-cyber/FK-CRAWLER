#!/usr/bin/env python3
"""Start the long-lived scheduler process (daily crawl via APScheduler).

Usage:
    python -m scripts.run_scheduler
"""
from __future__ import annotations

import asyncio

from app.scheduler.scheduler import main

if __name__ == "__main__":
    asyncio.run(main())
