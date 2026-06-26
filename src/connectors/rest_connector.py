"""REST client implementation of the ERP write connector."""
import requests
import logging
from .erp_connector import ERPConnector

logger = logging.getLogger(__name__)


class RESTConnector(ERPConnector):
    """Configuration-driven REST connector for ERP write operations."""

    def __init__(self, config: dict):
        self.config = config.get("erp", {})
        self.base_url = self.config.get("base_url", "").rstrip("/")
        self.timeout = int(self.config.get("timeout", 30))
        self.auth_type = self.config.get("auth_type", "api_key")
        self.auth_config = self.config.get("authentication", {})
        self.endpoints = self.config.get("endpoints", {})

    def _get_headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.auth_type == "api_key":
            api_key = self.auth_config.get("api_key", "")
            headers["X-API-Key"] = api_key
        elif self.auth_type == "bearer":
            token = self.auth_config.get("token", "")
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def approve_invoice(self, invoice_number: str) -> bool:
        endpoint_template = self.endpoints.get("approve_invoice", {}).get("rest", "")
        if not endpoint_template:
            logger.error("REST endpoint for approve_invoice not defined in configuration")
            return False

        path = endpoint_template.replace("{invoice_id}", invoice_number)
        url = f"{self.base_url}{path}"
        headers = self._get_headers()

        try:
            logger.info(f"REST POST request to {url}")
            response = requests.post(
                url,
                headers=headers,
                json={"status": "APPROVED"},
                timeout=self.timeout
            )
            logger.info(f"REST response status: {response.status_code}, response body: {response.text}")
            return response.status_code in (200, 201, 204)
        except Exception as e:
            logger.error(f"REST approve_invoice failed: {e}")
            return False

    def approve_purchase_order(self, po_number: str) -> bool:
        endpoint_template = self.endpoints.get("approve_purchase_order", {}).get("rest", "")
        if not endpoint_template:
            logger.error("REST endpoint for approve_purchase_order not defined in configuration")
            return False

        path = endpoint_template.replace("{po_number}", po_number)
        url = f"{self.base_url}{path}"
        headers = self._get_headers()

        try:
            logger.info(f"REST POST request to {url}")
            response = requests.post(
                url,
                headers=headers,
                json={"status": "APPROVED"},
                timeout=self.timeout
            )
            logger.info(f"REST response status: {response.status_code}, response body: {response.text}")
            return response.status_code in (200, 201, 204)
        except Exception as e:
            logger.error(f"REST approve_purchase_order failed: {e}")
            return False
