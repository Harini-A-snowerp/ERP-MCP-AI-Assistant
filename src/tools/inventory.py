"""Inventory tools for Oracle ERP MCP Server."""
import logging
from typing import List, Dict, Any, Optional
from ..connectors.oracle_db import OracleDBConnector
from ..schema_loader import SchemaLoader

logger = logging.getLogger(__name__)


class InventoryTools:
    """Tools for managing Inventory in Oracle ERP."""
    
    def __init__(self, db: OracleDBConnector, schema: SchemaLoader):
        self.db = db
        self.schema = schema
    
    def get_inventory_levels(
        self,
        item_name: Optional[str] = None,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        try:
            inv_table = self.schema.get("inventory", "table")
            inv_name = self.schema.get("inventory", "name")

            if not all([inv_table, inv_name]):
                logger.error("Missing required schema configuration for inventory")
                return []

            query = f"SELECT * FROM {inv_table}"

            params = {}

            if item_name:
                query += f" WHERE UPPER({inv_name}) LIKE UPPER(:item_name)"
                params["item_name"] = f"%{item_name}%"

            query += f" FETCH FIRST {limit} ROWS ONLY"

            logger.info(f"Fetching inventory levels (limit: {limit})")
            return self.db.execute_query(query, params if params else None)

        except Exception as e:
            logger.error(f"Error fetching inventory levels: {e}")
            return []

    def get_low_stock_items(self, limit: int = 50) -> List[Dict[str, Any]]:
        try:
            inv_table = self.schema.get("inventory", "table")
            inv_quantity = self.schema.get("inventory", "quantity")
            inv_reorder = self.schema.get("inventory", "reorder")

            if not all([inv_table, inv_quantity, inv_reorder]):
                logger.error("Missing required schema configuration for low stock items")
                return []

            query = f"""
                SELECT * FROM {inv_table}
                WHERE {inv_quantity} <= {inv_reorder}
                FETCH FIRST {limit} ROWS ONLY
            """

            logger.info(f"Fetching low stock items (limit: {limit})")
            return self.db.execute_query(query)

        except Exception as e:
            logger.error(f"Error fetching low stock items: {e}")
            return []

    def get_reorder_report(self) -> Dict[str, Any]:
        try:
            inv_table = self.schema.get("inventory", "table")
            inv_id = self.schema.get("inventory", "id")
            inv_name = self.schema.get("inventory", "name")
            inv_quantity = self.schema.get("inventory", "quantity")
            inv_reorder = self.schema.get("inventory", "reorder")
            
            if not all([inv_table, inv_id, inv_name, inv_quantity, inv_reorder]):
                logger.error("Missing required schema configuration for reorder report")
                return {"error": "Missing schema configuration"}
            
            query = f"""
                SELECT 
                    {inv_id},
                    {inv_name},
                    ITEM_CODE,
                    {inv_quantity} as current_quantity,
                    {inv_reorder} as reorder_point,
                    ({inv_reorder} - {inv_quantity}) as quantity_needed,
                    UNIT_PRICE
                FROM {inv_table}
                WHERE {inv_quantity} <= {inv_reorder}
                ORDER BY ({inv_reorder} - {inv_quantity}) DESC
            """
            
            logger.info("Generating reorder report")
            results = self.db.execute_query(query)
            
            if not results:
                return {
                    "items_to_reorder": [],
                    "total_items": 0,
                    "total_estimated_cost": 0.0,
                    "recommendation": "All items are above reorder point"
                }
            
            items_to_reorder = []
            total_estimated_cost = 0.0
            
            for row in results:
                item_id = row.get(inv_id)
                item_code = row.get("ITEM_CODE", "UNKNOWN")
                item_name = row.get(inv_name, "UNKNOWN")
                current_quantity = row.get("current_quantity", 0) or 0
                reorder_point = row.get("reorder_point", 0) or 0
                quantity_needed = row.get("quantity_needed", 0) or 0
                unit_price = row.get("UNIT_PRICE", 0) or 0
                
                estimated_reorder_cost = quantity_needed * unit_price
                total_estimated_cost += estimated_reorder_cost
                
                # Determine urgency level
                if current_quantity <= 0:
                    urgency_level = "CRITICAL - OUT OF STOCK"
                elif current_quantity <= (reorder_point * 0.25):
                    urgency_level = "URGENT - Very low stock"
                else:
                    urgency_level = "LOW - Below reorder point"
                
                items_to_reorder.append({
                    "item_id": item_id,
                    "item_code": item_code,
                    "item_name": item_name,
                    "current_quantity": current_quantity,
                    "reorder_point": reorder_point,
                    "quantity_needed": quantity_needed,
                    "unit_price": unit_price,
                    "estimated_reorder_cost": estimated_reorder_cost,
                    "urgency_level": urgency_level
                })
            
            total_items = len(items_to_reorder)
            total_estimated_cost = round(total_estimated_cost, 2)
            recommendation = f"Raise {total_items} purchase orders with total estimated spend of {total_estimated_cost}"
            
            return {
                "items_to_reorder": items_to_reorder,
                "total_items": total_items,
                "total_estimated_cost": total_estimated_cost,
                "recommendation": recommendation
            }
        
        except Exception as e:
            logger.error(f"Error generating reorder report: {e}")
            return {"error": str(e)}