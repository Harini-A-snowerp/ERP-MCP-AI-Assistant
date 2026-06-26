"""Schema loader module for reading YAML configuration."""
from pathlib import Path
import os
import logging
import yaml
from typing import Any, Optional

logger = logging.getLogger(__name__)


class SchemaLoader:
    """Loads and manages schema configuration from YAML file.

    Behavior:
    - If the `SCHEMA_CONFIG` environment variable is set, use it.
    - Otherwise fall back to the repository `config/schema_default.yaml` file.
    - Relative paths are resolved relative to the repository root.
    """

    def __init__(self):
        repo_root = Path(__file__).resolve().parents[1]
        env_path = os.getenv("SCHEMA_CONFIG")

        if env_path:
            cfg_path = Path(env_path)
            if not cfg_path.is_absolute():
                cfg_path = (repo_root / cfg_path).resolve()
        else:
            cfg_path = (repo_root / "config" / "schema_default.yaml").resolve()

        self.config_path = str(cfg_path)
        self.schema = self._load_schema()

    def _load_schema(self) -> dict:
        """
        Load and parse the YAML schema configuration file.

        Returns:
            Dictionary containing the schema configuration

        Raises:
            FileNotFoundError: If config file doesn't exist
            yaml.YAMLError: If YAML is invalid
        """
        try:
            cfg = Path(self.config_path)
            if not cfg.exists():
                raise FileNotFoundError(f"Schema config file not found: {self.config_path}")

            with cfg.open("r", encoding="utf-8") as f:
                config = yaml.safe_load(f)

            logger.info(f"Schema configuration loaded from {self.config_path}")
            return config or {}

        except FileNotFoundError as e:
            logger.error(f"Schema file error: {e}")
            raise
        except yaml.YAMLError as e:
            logger.error(f"YAML parsing error: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error loading schema: {e}")
            raise

    def get(self, *keys: str) -> Optional[Any]:
        """
        Retrieve a value from the schema using nested keys.

        Args:
            *keys: Variable number of keys for nested dictionary access

        Returns:
            The value at the specified key path, or None if not found
        """
        try:
            value = self.schema
            for key in keys:
                if isinstance(value, dict):
                    value = value.get(key)
                    if value is None:
                        logger.warning(f"Key not found in schema: {'.'.join(keys)}")
                        return None
                else:
                    logger.warning(f"Cannot access key {key} on non-dict value")
                    return None

            return value

        except Exception as e:
            logger.error(f"Error accessing schema with keys {keys}: {e}")
            return None
