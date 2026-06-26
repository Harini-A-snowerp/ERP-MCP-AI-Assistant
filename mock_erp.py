"""Mock ERP Server simulating REST and SOAP endpoints for Oracle ERP write operations."""
import os
import re
import logging
from datetime import datetime
from flask import Flask, request, jsonify

# Load env variables
from dotenv import load_dotenv
load_dotenv()

from src.connectors.oracle_db import OracleDBConnector
from src.schema_loader import SchemaLoader

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("mock_erp")

app = Flask(__name__)

# Initialize DB connection and Schema Loader
db = OracleDBConnector()
if not db.connect():
    logger.error("Failed to connect to the database in Mock ERP Server")
schema = SchemaLoader()


def write_audit_log(event_name: str, success: bool, details: str):
    """Write system event to audit log in pipe-separated format."""
    audit_file = os.getenv("AUDIT_LOG_FILE", "logs/audit.log")
    log_dir = os.path.dirname(audit_file)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status = "SUCCESS" if success else "FAILURE"
    log_line = f"{timestamp} | mock_erp_system | system | {event_name} | {status} | {details}\n"
    
    try:
        with open(audit_file, "a", encoding="utf-8") as f:
            f.write(log_line)
    except Exception as e:
        logger.error(f"Failed to write to audit log: {e}")


# ─────────────────────────────────────────
# REST ENDPOINTS
# ─────────────────────────────────────────

@app.route("/mock-erp/api/v1/invoices/<invoice_id>/approve", methods=["POST"])
def approve_invoice_rest(invoice_id):
    # Auth check (X-API-Key validation)
    api_key = request.headers.get("X-API-Key")
    expected_key = os.getenv("ERP_API_KEY", "mock_key_123")
    
    if api_key != expected_key:
        logger.warning(f"REST Auth failed: Received X-API-Key = '{api_key}', Expected = '{expected_key}'")
        write_audit_log("REST_APPROVE_INVOICE", False, f"Unauthorized access attempt for invoice {invoice_id}")
        return jsonify({"error": "Unauthorized"}), 401
        
    invoice_table = schema.get("invoices", "table")
    invoice_number_col = schema.get("invoices", "invoice_number")
    invoice_status = schema.get("invoices", "status")
    
    if not all([invoice_table, invoice_number_col, invoice_status]):
        logger.error("Missing schema configurations for invoices")
        return jsonify({"error": "Missing schema configuration"}), 500

    query = f"""
        UPDATE {invoice_table}
        SET {invoice_status} = 'APPROVED'
        WHERE {invoice_number_col} = :invoice_number
    """
    success = db.execute_dml(query, {"invoice_number": invoice_id})
    
    if success:
        details = f"Invoice {invoice_id} status updated to APPROVED in database"
        logger.info(details)
        write_audit_log("REST_APPROVE_INVOICE", True, details)
        return jsonify({
            "invoiceNumber": invoice_id,
            "status": "APPROVED",
            "message": "Invoice approved successfully via REST integration",
            "timestamp": datetime.utcnow().isoformat() + "Z"
        }), 200
    else:
        details = f"Failed to update invoice {invoice_id} status in database"
        logger.error(details)
        write_audit_log("REST_APPROVE_INVOICE", False, details)
        return jsonify({"error": "Database DML failed"}), 500


@app.route("/mock-erp/api/v1/purchaseOrders/<po_number>/approve", methods=["POST"])
def approve_purchase_order_rest(po_number):
    # Auth check
    api_key = request.headers.get("X-API-Key")
    expected_key = os.getenv("ERP_API_KEY", "mock_key_123")
    
    if api_key != expected_key:
        logger.warning(f"REST Auth failed: Received X-API-Key = '{api_key}', Expected = '{expected_key}'")
        write_audit_log("REST_APPROVE_PO", False, f"Unauthorized access attempt for PO {po_number}")
        return jsonify({"error": "Unauthorized"}), 401
        
    po_table = schema.get("purchase_orders", "header_table")
    po_number_col = schema.get("purchase_orders", "po_number")
    po_status = schema.get("purchase_orders", "status")
    
    if not all([po_table, po_number_col, po_status]):
        logger.error("Missing schema configurations for purchase orders")
        return jsonify({"error": "Missing schema configuration"}), 500

    query = f"""
        UPDATE {po_table}
        SET {po_status} = 'APPROVED'
        WHERE {po_number_col} = :po_number
    """
    success = db.execute_dml(query, {"po_number": po_number})
    
    if success:
        details = f"Purchase Order {po_number} status updated to APPROVED in database"
        logger.info(details)
        write_audit_log("REST_APPROVE_PO", True, details)
        return jsonify({
            "poNumber": po_number,
            "status": "APPROVED",
            "message": "Purchase Order approved successfully via REST integration",
            "timestamp": datetime.utcnow().isoformat() + "Z"
        }), 200
    else:
        details = f"Failed to update PO {po_number} status in database"
        logger.error(details)
        write_audit_log("REST_APPROVE_PO", False, details)
        return jsonify({"error": "Database DML failed"}), 500


# ─────────────────────────────────────────
# SOAP ENDPOINTS
# ─────────────────────────────────────────

@app.route("/mock-erp/soap", methods=["POST"])
def soap_endpoint():
    data = request.data.decode("utf-8")
    soap_action = request.headers.get("SOAPAction", "")
    logger.info(f"Received SOAP action header: '{soap_action}'")

    # Simple check for SOAP action or XML content
    if "ApproveInvoice" in data or "ApproveInvoice" in soap_action:
        # Extract invoiceNumber using regex
        match = re.search(r"<invoiceNumber>([^<]+)</invoiceNumber>", data)
        if not match:
            return soap_error_response("Missing invoiceNumber node in SOAP request"), 500
        
        invoice_id = match.group(1)
        invoice_table = schema.get("invoices", "table")
        invoice_number_col = schema.get("invoices", "invoice_number")
        invoice_status = schema.get("invoices", "status")
        
        query = f"""
            UPDATE {invoice_table}
            SET {invoice_status} = 'APPROVED'
            WHERE {invoice_number_col} = :invoice_number
        """
        success = db.execute_dml(query, {"invoice_number": invoice_id})
        
        if success:
            details = f"Invoice {invoice_id} status updated to APPROVED via SOAP in database"
            logger.info(details)
            write_audit_log("SOAP_APPROVE_INVOICE", True, details)
            return soap_invoice_response("SUCCESS")
        else:
            details = f"Failed to update invoice {invoice_id} via SOAP"
            logger.error(details)
            write_audit_log("SOAP_APPROVE_INVOICE", False, details)
            return soap_invoice_response("FAILED")

    elif "ApprovePurchaseOrder" in data or "ApprovePurchaseOrder" in soap_action:
        # Extract poNumber using regex
        match = re.search(r"<poNumber>([^<]+)</poNumber>", data)
        if not match:
            return soap_error_response("Missing poNumber node in SOAP request"), 500
            
        po_number = match.group(1)
        po_table = schema.get("purchase_orders", "header_table")
        po_number_col = schema.get("purchase_orders", "po_number")
        po_status = schema.get("purchase_orders", "status")
        
        query = f"""
            UPDATE {po_table}
            SET {po_status} = 'APPROVED'
            WHERE {po_number_col} = :po_number
        """
        success = db.execute_dml(query, {"po_number": po_number})
        
        if success:
            details = f"Purchase Order {po_number} status updated to APPROVED via SOAP in database"
            logger.info(details)
            write_audit_log("SOAP_APPROVE_PO", True, details)
            return soap_po_response("SUCCESS")
        else:
            details = f"Failed to update PO {po_number} via SOAP"
            logger.error(details)
            write_audit_log("SOAP_APPROVE_PO", False, details)
            return soap_po_response("FAILED")
            
    else:
        logger.warning(f"Unknown SOAP action. Body sample: {data[:100]}")
        return soap_error_response("Unknown SOAP Action"), 400


def soap_invoice_response(result: str) -> str:
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <ApproveInvoiceResponse xmlns="http://oracle.erp.mcp/soap/">
      <ApproveInvoiceResult>{result}</ApproveInvoiceResult>
    </ApproveInvoiceResponse>
  </soap:Body>
</soap:Envelope>"""
    return app.response_class(xml, content_type="text/xml; charset=utf-8")


def soap_po_response(result: str) -> str:
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <ApprovePurchaseOrderResponse xmlns="http://oracle.erp.mcp/soap/">
      <ApprovePurchaseOrderResult>{result}</ApprovePurchaseOrderResult>
    </ApprovePurchaseOrderResponse>
  </soap:Body>
</soap:Envelope>"""
    return app.response_class(xml, content_type="text/xml; charset=utf-8")


def soap_error_response(message: str) -> str:
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
  <soap:Body>
    <soap:Fault>
      <faultcode>soap:Client</faultcode>
      <faultstring>{message}</faultstring>
    </soap:Fault>
  </soap:Body>
</soap:Envelope>"""
    return app.response_class(xml, content_type="text/xml; charset=utf-8")


if __name__ == "__main__":
    write_audit_log("MOCK_ERP_START", True, "Mock ERP Server starting up on port 8080")
    app.run(debug=True, port=8080)
