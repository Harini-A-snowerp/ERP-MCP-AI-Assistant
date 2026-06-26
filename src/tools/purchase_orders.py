"""Purchase Order tools for Oracle ERP MCP Server."""
import logging
from typing import List, Dict, Any, Optional
from ..connectors.oracle_db import OracleDBConnector
from ..schema_loader import SchemaLoader

logger = logging.getLogger(__name__)


class PurchaseOrderTools:
    """Tools for managing Purchase Orders in Oracle ERP."""
    
    def __init__(self, db: OracleDBConnector, schema: SchemaLoader, erp_connector=None):
        self.db = db
        self.schema = schema
        self.erp_connector = erp_connector
    
    def get_open_purchase_orders(
        self,
        vendor_name: Optional[str] = None,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        try:
            po_table = self.schema.get("purchase_orders", "header_table")
            vendor_table = self.schema.get("vendors", "table")
            po_status = self.schema.get("purchase_orders", "status")
            vendor_name_col = self.schema.get("vendors", "name")
            vendor_id_col = self.schema.get("vendors", "id")
            po_vendor_id = self.schema.get("purchase_orders", "vendor_id")

            if not all([po_table, vendor_table, po_status, vendor_name_col, vendor_id_col, po_vendor_id]):
                logger.error("Missing required schema configuration for purchase orders")
                return []

            query = f"""
                SELECT ph.*, v.{vendor_name_col}
                FROM {po_table} ph
                JOIN {vendor_table} v ON ph.{po_vendor_id} = v.{vendor_id_col}
                WHERE ph.{po_status} = 'OPEN'
            """

            params = {}

            if vendor_name:
                query += f" AND UPPER(v.{vendor_name_col}) LIKE UPPER(:vendor_name)"
                params["vendor_name"] = f"%{vendor_name}%"

            query += f" FETCH FIRST {limit} ROWS ONLY"

            logger.info(f"Fetching open purchase orders (limit: {limit})")
            return self.db.execute_query(query, params if params else None)

        except Exception as e:
            logger.error(f"Error fetching open purchase orders: {e}")
            return []

    def get_purchase_order_by_number(self, po_number: str) -> Optional[Dict[str, Any]]:
        try:
            po_table = self.schema.get("purchase_orders", "header_table")
            po_number_col = self.schema.get("purchase_orders", "po_number")

            if not all([po_table, po_number_col]):
                logger.error("Missing required schema configuration for purchase order lookup")
                return None

            query = f"""
                SELECT * FROM {po_table}
                WHERE {po_number_col} = :po_number
            """

            params = {"po_number": po_number}

            logger.info(f"Fetching purchase order: {po_number}")
            results = self.db.execute_query(query, params)

            return results[0] if results else None

        except Exception as e:
            logger.error(f"Error fetching purchase order {po_number}: {e}")
            return None

    def approve_purchase_order(self, po_number: str) -> bool:
        if self.erp_connector:
            logger.info(f"Approving purchase order {po_number} via ERP Integration layer")
            return self.erp_connector.approve_purchase_order(po_number)

        logger.warning(f"No ERP integration connector found. Falling back to direct database update for purchase order {po_number}")
        try:
            po_table = self.schema.get("purchase_orders", "header_table")
            po_number_col = self.schema.get("purchase_orders", "po_number")
            po_status = self.schema.get("purchase_orders", "status")

            if not all([po_table, po_number_col, po_status]):
                logger.error("Missing required schema configuration for PO approval")
                return False

            query = f"""
                UPDATE {po_table}
                SET {po_status} = 'APPROVED'
                WHERE {po_number_col} = :po_number
            """

            params = {"po_number": po_number}

            logger.info(f"Approving purchase order (direct DB write): {po_number}")
            return self.db.execute_dml(query, params)

        except Exception as e:
            logger.error(f"Error approving purchase order {po_number}: {e}")
            return False

    def get_vendor_spend_analysis(self) -> List[Dict[str, Any]]:
        try:
            vendor_table = self.schema.get("vendors", "table")
            vendor_id = self.schema.get("vendors", "id")
            vendor_name = self.schema.get("vendors", "name")
            po_table = self.schema.get("purchase_orders", "header_table")
            po_vendor_id = self.schema.get("purchase_orders", "vendor_id")
            po_amount = self.schema.get("purchase_orders", "amount")
            po_status = self.schema.get("purchase_orders", "status")
            
            invoice_table = self.schema.get("invoices", "table")
            invoice_amount = self.schema.get("invoices", "amount")
            invoice_status = self.schema.get("invoices", "status")
            invoice_vendor_id = self.schema.get("invoices", "vendor_id")
            
            if not all([vendor_table, vendor_id, vendor_name, po_table, po_vendor_id, po_amount, 
                       po_status, invoice_table, invoice_amount, invoice_status, invoice_vendor_id]):
                logger.error("Missing required schema configuration for vendor spend analysis")
                return []
            
            query = f"""
                SELECT 
                    v.{vendor_id} as vendor_id,
                    v.{vendor_name} as vendor_name,
                    COUNT(DISTINCT ph.{po_vendor_id}) as total_purchase_orders,
                    NVL(SUM(CASE WHEN ph.{po_status} = 'OPEN' THEN ph.{po_amount} ELSE 0 END), 0) as open_po_amount,
                    NVL(SUM(CASE WHEN ph.{po_status} = 'APPROVED' THEN ph.{po_amount} ELSE 0 END), 0) as approved_po_amount,
                    NVL((SELECT SUM({invoice_amount}) FROM {invoice_table} 
                         WHERE {invoice_status} = 'APPROVED' AND {invoice_vendor_id} = v.{vendor_id}), 0) as total_invoiced,
                    NVL((SELECT SUM({invoice_amount}) FROM {invoice_table} 
                         WHERE {invoice_status} = 'PENDING' AND {invoice_vendor_id} = v.{vendor_id}), 0) as pending_invoice_amount
                FROM {vendor_table} v
                LEFT JOIN {po_table} ph ON v.{vendor_id} = ph.{po_vendor_id}
                GROUP BY v.{vendor_id}, v.{vendor_name}
                ORDER BY approved_po_amount DESC
            """
            
            logger.info("Generating vendor spend analysis")
            results = self.db.execute_query(query)
            
            # Convert all amount fields to float
            for row in results:
                if "open_po_amount" in row:
                    row["open_po_amount"] = float(row["open_po_amount"] or 0)
                if "approved_po_amount" in row:
                    row["approved_po_amount"] = float(row["approved_po_amount"] or 0)
                if "total_invoiced" in row:
                    row["total_invoiced"] = float(row["total_invoiced"] or 0)
                if "pending_invoice_amount" in row:
                    row["pending_invoice_amount"] = float(row["pending_invoice_amount"] or 0)
            
            return results
        
        except Exception as e:
            logger.error(f"Error generating vendor spend analysis: {e}")
            return []