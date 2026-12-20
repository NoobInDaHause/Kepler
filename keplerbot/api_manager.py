from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Optional

from dotenv import dotenv_values, load_dotenv, set_key, unset_key

EXCLUDED_ENV_KEYS = {"TOKEN"}


class ApiManager:
    def __init__(self) -> None:
        self.env_path = Path(__file__).resolve().parents[1] / ".env"

    def add_api(self, api_name: str, api_key: str) -> str:
        """
        Add an API key to the environment configuration. Return the added API key.

        Args:
            api_name: The name used to identify the API key.
            api_key: The API key to store.

        Returns:
            The added API key.

        Raises:
            KeyError: If an API key with the given name already exists.
        """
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
        """
        Remove an API key from the environment configuration.

        Args:
            api_name: The name of the API key to remove.

        Returns:
            True
        
        Raises:
            KeyError: If the API key with the given name does not exist.
        """
        values = dotenv_values(self.env_path)

        if api_name not in values:
            raise KeyError(f"API name {api_name!r} does not exist.")

        unset_key(str(self.env_path), api_name)
        load_dotenv(self.env_path, override=True)
        os.environ.pop(api_name, None)

        return True

    def get_all_apis(self) -> Dict[str, Optional[str]]:
        """
        Return all configured API credentials. Exclude environment variables reserved for other purposes.

        Returns:
            A mapping of API names to their configured credentials.
        """
        values = dotenv_values(self.env_path)

        return {k: v for k, v in values.items() if k.upper() not in EXCLUDED_ENV_KEYS}

    def get_api(self, api_name: str) -> str:
        """
        Retrieve the API key for the specified API name.

        Args:
            api_name: The name of the API key to retrieve.

        Returns:
            The API key as a string.

        Raises:
            KeyError: If the API key with the given name does not exist.
        """
        values = self.get_all_apis()

        if api_name not in values:
            raise KeyError(f"API name {api_name!r} does not exist.")

        return values[api_name]
