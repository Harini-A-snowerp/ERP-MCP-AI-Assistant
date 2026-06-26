"""Abstract base class and factory for ERP write connectors."""
import os
import re
import yaml
import logging
from abc import ABC, abstractmethod
from pathlib import Path

logger = logging.getLogger(__name__)


def load_erp_config(path: str) -> dict:
    """Load erp_config.yaml and resolve environment variables of form ${VAR_NAME}."""
    try:
        if not os.path.exists(path):
            raise FileNotFoundError(f"ERP Config file not found at {path}")

        with open(path, "r", encoding="utf-8") as f:
            content = f.read()

        # Regular expression to match ${VAR_NAME}
        pattern = re.compile(r"\$\{([^}]+)\}")

        def replacer(match):
            env_var = match.group(1)
            val = os.getenv(env_var)
            if val is None:
                logger.warning(f"Environment variable {env_var} is not set.")
                return ""
            return val

        resolved_content = pattern.sub(replacer, content)
        return yaml.safe_load(resolved_content) or {}
    except Exception as e:
        logger.error(f"Error loading ERP config: {e}")
        return {}


class ERPConnector(ABC):
    """Abstract Base Class for ERP Write Connectors."""

    @abstractmethod
    def approve_invoice(self, invoice_number: str) -> bool:
        """Approve an invoice in the ERP system."""
        pass

    @abstractmethod
    def approve_purchase_order(self, po_number: str) -> bool:
        """Approve a purchase order in the ERP system."""
        pass


def get_erp_connector() -> ERPConnector:
    """Factory function to load configuration and return the active ERP connector."""
    repo_root = Path(__file__).resolve().parents[2]
    config_path = os.getenv("ERP_CONFIG_PATH")

    if config_path:
        cfg_path = Path(config_path)
        if not cfg_path.is_absolute():
            cfg_path = (repo_root / cfg_path).resolve()
    else:
        cfg_path = (repo_root / "config" / "erp_config.yaml").resolve()

    logger.info(f"Loading ERP integration settings from {cfg_path}")
    config = load_erp_config(str(cfg_path))
    
    erp_config = config.get("erp", {})
    connector_type = erp_config.get("connector_type", "rest").lower()
    
    if connector_type == "rest":
        from .rest_connector import RESTConnector
        logger.info("Initializing REST ERP Connector")
        return RESTConnector(config)
    elif connector_type == "soap":
        from .soap_connector import SOAPConnector
        logger.info("Initializing SOAP ERP Connector")
        return SOAPConnector(config)
    else:
        raise ValueError(f"Unsupported ERP connector type: {connector_type}")
