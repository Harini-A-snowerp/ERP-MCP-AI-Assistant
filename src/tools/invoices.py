"""Invoice tools for Oracle ERP MCP Server."""
import logging
from typing import List, Dict, Any
from ..connectors.oracle_db import OracleDBConnector
from ..schema_loader import SchemaLoader

logger = logging.getLogger(__name__)


class InvoiceTools:
    """Tools for managing Invoices in Oracle ERP."""
    
    def __init__(self, db: OracleDBConnector, schema: SchemaLoader, erp_connector=None):
        self.db = db
        self.schema = schema
        self.erp_connector = erp_connector
    
    def get_pending_invoices(self, limit: int = 50) -> List[Dict[str, Any]]:
        try:
            invoice_table = self.schema.get("invoices", "table")
            invoice_status = self.schema.get("invoices", "status")
            
            if not all([invoice_table, invoice_status]):
                logger.error("Missing required schema configuration for invoices")
                return []
            
            query = f"""
                SELECT * FROM {invoice_table}
                WHERE {invoice_status} = 'PENDING'
                FETCH FIRST {limit} ROWS ONLY
            """
            
            logger.info(f"Fetching pending invoices (limit: {limit})")
            return self.db.execute_query(query)
        
        except Exception as e:
            logger.error(f"Error fetching pending invoices: {e}")
            return []
    
    def approve_invoice(self, invoice_number: str) -> bool:
        if self.erp_connector:
            logger.info(f"Approving invoice {invoice_number} via ERP Integration layer")
            return self.erp_connector.approve_invoice(invoice_number)

        logger.warning(f"No ERP integration connector found. Falling back to direct database update for invoice {invoice_number}")
        try:
            invoice_table = self.schema.get("invoices", "table")
            invoice_number_col = self.schema.get("invoices", "invoice_number")
            invoice_status = self.schema.get("invoices", "status")
            
            if not all([invoice_table, invoice_number_col, invoice_status]):
                logger.error("Missing required schema configuration for invoice approval")
                return False
            
            query = f"""
                UPDATE {invoice_table}
                SET {invoice_status} = 'APPROVED'
                WHERE {invoice_number_col} = :invoice_number
            """
            
            params = {"invoice_number": invoice_number}
            
            logger.info(f"Approving invoice (direct DB write): {invoice_number}")
            return self.db.execute_dml(query, params)
        
        except Exception as e:
            logger.error(f"Error approving invoice {invoice_number}: {e}")
            return False
    
    def get_invoices_by_vendor(self, vendor_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        try:
            invoice_table = self.schema.get("invoices", "table")
            vendor_id_col = self.schema.get("invoices", "vendor_id")
            
            if not all([invoice_table, vendor_id_col]):
                logger.error("Missing required schema configuration for vendor invoice lookup")
                return []
            
            query = f"""
                SELECT * FROM {invoice_table}
                WHERE {vendor_id_col} = :vendor_id
                FETCH FIRST {limit} ROWS ONLY
            """
            
            params = {"vendor_id": vendor_id}
            
            logger.info(f"Fetching invoices for vendor ID: {vendor_id}")
            return self.db.execute_query(query, params)
        
        except Exception as e:
            logger.error(f"Error fetching invoices for vendor {vendor_id}: {e}")
            return []

    def get_invoice_aging_report(self) -> Dict[str, Any]:
        try:
            invoice_table = self.schema.get("invoices", "table")
            invoice_status = self.schema.get("invoices", "status")
            invoice_amount = self.schema.get("invoices", "amount")
            invoice_date = self.schema.get("invoices", "date")
            
            if not all([invoice_table, invoice_status, invoice_amount, invoice_date]):
                logger.error("Missing required schema configuration for invoice aging report")
                return {"error": "Missing schema configuration"}
            
            query = f"""
                SELECT 
                    TRUNC((SYSDATE - {invoice_date})) as days_outstanding,
                    COUNT(*) as invoice_count,
                    SUM({invoice_amount}) as bucket_total
                FROM {invoice_table}
                WHERE {invoice_status} = 'PENDING'
                GROUP BY TRUNC((SYSDATE - {invoice_date}))
                ORDER BY days_outstanding
            """
            
            logger.info("Generating invoice aging report")
            results = self.db.execute_query(query)
            
            aging_summary = {
                "0-30": {"count": 0, "total_amount": 0},
                "31-60": {"count": 0, "total_amount": 0},
                "61-90": {"count": 0, "total_amount": 0},
                "over_90": {"count": 0, "total_amount": 0}
            }
            
            total_outstanding = 0
            total_invoices = 0
            
            for row in results:
                days = row.get("days_outstanding", 0)
                count = row.get("invoice_count", 0)
                amount = row.get("bucket_total", 0) or 0
                
                total_outstanding += amount
                total_invoices += count
                
                if days <= 30:
                    aging_summary["0-30"]["count"] += count
                    aging_summary["0-30"]["total_amount"] += amount
                elif days <= 60:
                    aging_summary["31-60"]["count"] += count
                    aging_summary["31-60"]["total_amount"] += amount
                elif days <= 90:
                    aging_summary["61-90"]["count"] += count
                    aging_summary["61-90"]["total_amount"] += amount
                else:
                    aging_summary["over_90"]["count"] += count
                    aging_summary["over_90"]["total_amount"] += amount
            
            return {
                "aging_summary": aging_summary,
                "total_outstanding": total_outstanding,
                "total_invoices": total_invoices
            }
        
        except Exception as e:
            logger.error(f"Error generating invoice aging report: {e}")
            return {"error": str(e)}

    def match_invoice_to_po(self, invoice_number: str) -> Dict[str, Any]:
        try:
            invoice_table = self.schema.get("invoices", "table")
            invoice_number_col = self.schema.get("invoices", "invoice_number")
            invoice_amount = self.schema.get("invoices", "amount")
            invoice_vendor = self.schema.get("invoices", "vendor_id")
            
            po_table = self.schema.get("purchase_orders", "header_table")
            po_amount = self.schema.get("purchase_orders", "amount")
            po_vendor = self.schema.get("purchase_orders", "vendor_id")
            po_number_col = self.schema.get("purchase_orders", "po_number")
            
            if not all([invoice_table, invoice_number_col, invoice_amount, invoice_vendor,
                       po_table, po_amount, po_vendor, po_number_col]):
                logger.error("Missing required schema configuration for invoice-PO matching")
                return {"error": "Missing schema configuration"}
            
            # Fetch invoice details
            invoice_query = f"""
                SELECT {invoice_number_col}, {invoice_amount}, {invoice_vendor}
                FROM {invoice_table}
                WHERE {invoice_number_col} = :invoice_number
            """
            
            invoice_params = {"invoice_number": invoice_number}
            invoice_results = self.db.execute_query(invoice_query, invoice_params)
            
            if not invoice_results:
                return {
                    "invoice_number": invoice_number,
                    "match_status": "NOT_FOUND",
                    "recommendation": "HOLD"
                }
            
            invoice = invoice_results[0]
            invoice_amt = invoice.get(invoice_amount, 0) or 0
            vendor_id = invoice.get(invoice_vendor, 0)
            
            # Fetch matching PO
            po_query = f"""
                SELECT {po_number_col}, {po_amount}
                FROM {po_table}
                WHERE {po_vendor} = :vendor_id
                AND ROWNUM = 1
            """
            
            po_params = {"vendor_id": vendor_id}
            po_results = self.db.execute_query(po_query, po_params)
            
            if not po_results:
                return {
                    "invoice_number": invoice_number,
                    "vendor_id": vendor_id,
                    "invoice_amount": invoice_amt,
                    "match_status": "NO_PO_FOUND",
                    "recommendation": "HOLD"
                }
            
            po = po_results[0]
            po_amt = po.get(po_amount, 0) or 0
            po_num = po.get(po_number_col, "UNKNOWN")
            
            variance = invoice_amt - po_amt
            variance_percentage = (variance / po_amt * 100) if po_amt != 0 else 0
            
            if abs(variance_percentage) <= 5:
                match_status = "MATCHED"
                recommendation = "APPROVE"
            elif abs(variance_percentage) <= 10:
                match_status = "TOLERANCE_EXCEEDED"
                recommendation = "REVIEW"
            else:
                match_status = "MISMATCH"
                recommendation = "HOLD"
            
            logger.info(f"Completed invoice-PO match for invoice {invoice_number}")
            
            return {
                "invoice_number": invoice_number,
                "po_number": po_num,
                "vendor_id": vendor_id,
                "invoice_amount": invoice_amt,
                "po_amount": po_amt,
                "variance": variance,
                "variance_percentage": variance_percentage,
                "match_status": match_status,
                "recommendation": recommendation
            }
        
        except Exception as e:
            logger.error(f"Error matching invoice to PO: {e}")
            return {"error": str(e)}