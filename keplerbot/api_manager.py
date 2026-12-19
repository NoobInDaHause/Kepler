from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional

from dotenv import dotenv_values, load_dotenv, set_key, unset_key

EXCLUDED_ENV_KEYS = {"TOKEN"}


class EnvApiManager:
    def __init__(self) -> None:
        self.env_path = Path(__file__).resolve().parents[1] / ".env"

    def add_api(self, api_name: str, api_key: str) -> str:
        values = dotenv_values(self.env_path)

        if api_name in values:
            raise KeyError(f"API name {api_name!r} already exists.")

        set_key(
            str(self.env_path),
            api_name,
            api_key,
            quote_mode="always",
        )
        load_dotenv(self.env_path, override=True)

        return api_key

    def remove_api(self, api_name: str) -> bool:
        values = dotenv_values(self.env_path)

        if api_name not in values:
            raise KeyError(f"API name {api_name!r} does not exist.")

        unset_key(str(self.env_path), api_name)
        os.environ.pop(api_name, None)

        return True

    def get_all_apis(self) -> Dict[str, Optional[str]]:
        values = dotenv_values(self.env_path)

        return {k: v for k, v in values.items() if k.upper() not in EXCLUDED_ENV_KEYS}

    def get_api(self, api_name: str) -> str:
        values = self.get_all_apis()

        if api_name not in values:
            raise KeyError(f"API name {api_name!r} does not exist.")

        return values[api_name]
