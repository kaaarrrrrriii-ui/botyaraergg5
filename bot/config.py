from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(slots=True)
class Settings:
    bot_token: str
    admin_ids: set[int]
    database_url: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()

        bot_token = os.getenv("BOT_TOKEN", "").strip()
        if not bot_token:
            raise ValueError("BOT_TOKEN is required. Set it in .env.")

        admins_raw = os.getenv("ADMIN_IDS", "")
        admin_ids: set[int] = set()
        for raw_id in admins_raw.split(","):
            raw_id = raw_id.strip()
            if not raw_id:
                continue
            admin_ids.add(int(raw_id))

        database_url = os.getenv(
            "DATABASE_URL",
            "postgresql+asyncpg://postgres:postgres@localhost:5432/booking_bot",
        ).strip()
        return cls(bot_token=bot_token, admin_ids=admin_ids, database_url=database_url)
