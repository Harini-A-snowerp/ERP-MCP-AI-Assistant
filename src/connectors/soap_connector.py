"""SOAP client implementation of the ERP write connector."""
import requests
import logging
from .erp_connector import ERPConnector

logger = logging.getLogger(__name__)


class SOAPConnector(ERPConnector):
    """Configuration-driven SOAP connector for ERP write operations."""

    def __init__(self, config: dict):
        self.config = config.get("erp", {})
        self.soap_config = self.config.get("soap", {})
        self.timeout = int(self.config.get("timeout", 30))
        self.endpoints = self.config.get("endpoints", {})
        
        # Derive SOAP endpoint URL from wsdl_url
        self.endpoint_url = self.soap_config.get("wsdl_url", "").replace("/wsdl", "/soap").replace("?wsdl", "")

    def _get_headers(self, soap_action: str) -> dict:
        return {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": f"http://oracle.erp.mcp/soap/{soap_action}"
        }

    def _build_envelope(self, body_xml: str) -> str:
        return f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    {body_xml}
  </soap:Body>
</soap:Envelope>"""

    def approve_invoice(self, invoice_number: str) -> bool:
        action = self.endpoints.get("approve_invoice", {}).get("soap", "ApproveInvoice")
        if not action:
            logger.error("SOAP Action for approve_invoice not defined in configuration")
            return False

        body = f"""<{action} xmlns="http://oracle.erp.mcp/soap/">
      <invoiceNumber>{invoice_number}</invoiceNumber>
    </{action}>"""
        envelope = self._build_envelope(body)
        headers = self._get_headers(action)

        try:
            logger.info(f"SOAP POST request to {self.endpoint_url} with action {action}")
            response = requests.post(
                self.endpoint_url,
                headers=headers,
                data=envelope,
                timeout=self.timeout
            )
            logger.info(f"SOAP response status: {response.status_code}, response body: {response.text}")
            
            if response.status_code == 200:
                # Basic check for success in the XML response
                return "SUCCESS" in response.text or "approved" in response.text.lower()
            return False
        except Exception as e:
            logger.error(f"SOAP approve_invoice failed: {e}")
            return False

    def approve_purchase_order(self, po_number: str) -> bool:
        action = self.endpoints.get("approve_purchase_order", {}).get("soap", "ApprovePurchaseOrder")
        if not action:
            logger.error("SOAP Action for approve_purchase_order not defined in configuration")
            return False

        body = f"""<{action} xmlns="http://oracle.erp.mcp/soap/">
      <poNumber>{po_number}</poNumber>
    </{action}>"""
        envelope = self._build_envelope(body)
        headers = self._get_headers(action)

        try:
            logger.info(f"SOAP POST request to {self.endpoint_url} with action {action}")
            response = requests.post(
                self.endpoint_url,
                headers=headers,
                data=envelope,
                timeout=self.timeout
            )
            logger.info(f"SOAP response status: {response.status_code}, response body: {response.text}")
            
            if response.status_code == 200:
                return "SUCCESS" in response.text or "approved" in response.text.lower()
            return False
        except Exception as e:
            logger.error(f"SOAP approve_purchase_order failed: {e}")
            return False
