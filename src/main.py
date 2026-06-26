"""Main MCP Server for Oracle ERP On-Premises."""
import os
import sys
import logging
import json
import asyncio

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

# Load environment variables first before anything else, if available
if load_dotenv is not None:
    load_dotenv()

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp import types

from .connectors.oracle_db import OracleDBConnector
from .schema_loader import SchemaLoader
from .tools.purchase_orders import PurchaseOrderTools
from .tools.invoices import InvoiceTools
from .tools.inventory import InventoryTools
from .auth.jwt_handler import JWTHandler
from .auth.rbac import RBACHandler
from .audit.audit_logger import AuditLogger
from .connectors.erp_connector import get_erp_connector

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Initialize everything
# Load schema first (so missing schema is detected early)
schema = SchemaLoader()

# Initialize DB connector and attempt to connect; continue if DB unavailable
db = OracleDBConnector()
if not db.connect():
    logger.warning("Database unavailable — running in offline mode")

# Initialize ERP Write Connector
try:
    erp_connector = get_erp_connector()
    logger.info("ERP write connector successfully initialized")
except Exception as e:
    logger.error(f"Failed to initialize ERP write connector: {e}")
    erp_connector = None

po_tools = PurchaseOrderTools(db, schema, erp_connector)
invoice_tools = InvoiceTools(db, schema, erp_connector)
inventory_tools = InventoryTools(db, schema)

# Initialize authentication, authorization, and audit logging handlers
jwt_handler = JWTHandler()
rbac_handler = RBACHandler()
audit_logger = AuditLogger()

# Create MCP Server
app = Server("oracle-erp-mcp")


@app.list_tools()
async def list_tools() -> list[types.Tool]:

    logger.info("LIST_TOOLS FUNCTION ENTERED")
    # STEP A: Get current user from JWT token
    try:
        user_info = jwt_handler.get_current_user()
    except Exception as e:
        audit_logger.log_auth_failure(f"Failed to validate JWT: {str(e)}")
        logger.warning(f"Authentication failed in list_tools: {e}")
        return []

    # STEP B: Get allowed tools for this user
    allowed_tool_names = rbac_handler.get_allowed_tools(user_info.get("groups", []))

    # STEP C: Get human readable role names
    role_names = rbac_handler.get_user_role_names(user_info.get("groups", []))
    user_info["role_names"] = role_names

    # STEP D: Full list of all available tools
    all_tools = [
        types.Tool(
            name="get_open_purchase_orders",
            description="Fetch open purchase orders from Oracle ERP, optionally filtered by vendor name",
            inputSchema={
                "type": "object",
                "properties": {
                    "vendor_name": {
                        "type": "string",
                        "description": "Optional vendor name to filter by"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results (default: 50)"
                    }
                }
            }
        ),
        types.Tool(
            name="get_purchase_order_by_number",
            description="Fetch a specific purchase order by its PO number",
            inputSchema={
                "type": "object",
                "properties": {
                    "po_number": {
                        "type": "string",
                        "description": "The PO number to search for e.g. PO-2024-001"
                    }
                },
                "required": ["po_number"]
            }
        ),
        types.Tool(
            name="approve_purchase_order",
            description="Approve a purchase order by updating its status to APPROVED",
            inputSchema={
                "type": "object",
                "properties": {
                    "po_number": {
                        "type": "string",
                        "description": "The PO number to approve"
                    }
                },
                "required": ["po_number"]
            }
        ),
        types.Tool(
            name="get_pending_invoices",
            description="Fetch all invoices with PENDING status from Oracle ERP",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results (default: 50)"
                    }
                }
            }
        ),
        types.Tool(
            name="approve_invoice",
            description="Approve an invoice by updating its status to APPROVED",
            inputSchema={
                "type": "object",
                "properties": {
                    "invoice_number": {
                        "type": "string",
                        "description": "The invoice number to approve e.g. INV-2024-001"
                    }
                },
                "required": ["invoice_number"]
            }
        ),
        types.Tool(
            name="get_invoices_by_vendor",
            description="Fetch all invoices for a specific vendor by vendor ID",
            inputSchema={
                "type": "object",
                "properties": {
                    "vendor_id": {
                        "type": "integer",
                        "description": "The vendor ID to filter by e.g. 1"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results (default: 50)"
                    }
                },
                "required": ["vendor_id"]
            }
        ),
        types.Tool(
            name="get_inventory_levels",
            description="Fetch inventory items and their stock levels, optionally filtered by item name",
            inputSchema={
                "type": "object",
                "properties": {
                    "item_name": {
                        "type": "string",
                        "description": "Optional item name to filter by"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results (default: 50)"
                    }
                }
            }
        ),
        types.Tool(
            name="get_low_stock_items",
            description="Fetch inventory items where quantity is at or below reorder point",
            inputSchema={
                "type": "object",
                "properties": {
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results (default: 50)"
                    }
                }
            }
        ),
        types.Tool(
            name="get_invoice_aging_report",
            description="Generate an invoice aging report showing all pending invoices grouped by age buckets 0-30 days, 31-60 days, 61-90 days and over 90 days with totals and counts for each bucket",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        types.Tool(
            name="match_invoice_to_po",
            description="Perform a 3-way match check between an invoice and its purchase order to verify amounts match before approving. Returns match status and recommendation",
            inputSchema={
                "type": "object",
                "properties": {
                    "invoice_number": {
                        "type": "string",
                        "description": "The invoice number to match"
                    }
                },
                "required": ["invoice_number"]
            }
        ),
        types.Tool(
            name="get_vendor_spend_analysis",
            description="Analyze total spend per vendor showing open PO amounts, approved PO amounts, total invoiced and pending invoice amounts for each vendor",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        ),
        types.Tool(
            name="get_reorder_report",
            description="Generate an inventory reorder report showing all items below reorder point with quantity needed to restock and estimated total cost to raise purchase orders",
            inputSchema={
                "type": "object",
                "properties": {}
            }
        )
    ]

    # Filter tools based on user permissions
    filtered_tools = [tool for tool in all_tools if tool.name in allowed_tool_names]
    logger.info(f"User {user_info.get('username')} has access to {len(filtered_tools)} out of {len(all_tools)} tools")

    logger.info("LIST_TOOLS CALLED")
    logger.info(f"USER INFO: {user_info}")
    logger.info(f"GROUPS: {user_info.get('groups')}")
    logger.info(f"ALLOWED TOOLS: {allowed_tool_names}")
    logger.info(f"ROLE NAMES: {role_names}")
    logger.info(f"FILTERED COUNT: {len(filtered_tools)}")
    return filtered_tools


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    logger.info(f"Tool called: {name}")

    # STEP A: JWT Validation
    try:
        user_info = jwt_handler.get_current_user()
    except Exception as e:
        error_msg = f"Authentication failed: {str(e)}. Please provide a valid JWT token."
        audit_logger.log_auth_failure(f"JWT validation failed: {str(e)}")
        logger.error(f"JWT validation error: {e}")
        return [types.TextContent(type="text", text=error_msg)]

    # STEP B: Get role names for audit logging
    try:
        role_names = rbac_handler.get_user_role_names(user_info.get("groups", []))
        user_info["role_names"] = role_names
    except Exception as e:
        logger.error(f"Failed to get role names: {e}")
        user_info["role_names"] = []

    # STEP C: RBAC Permission Check
    try:
        has_permission = rbac_handler.has_permission(user_info.get("groups", []), name)
        if not has_permission:
            role_names_str = ",".join(user_info.get("role_names", [])) or "no_role_assigned"
            reason = f"Role {role_names_str} not permitted for {name}"
            audit_logger.log_access_denied(user_info, name, reason)
            error_msg = f"Access Denied. Your role ({role_names_str}) does not have permission to use {name}. Please contact your administrator."
            logger.warning(f"Access denied for {user_info.get('username')} to tool {name}")
            return [types.TextContent(type="text", text=error_msg)]
    except Exception as e:
        logger.error(f"RBAC check failed: {e}")
        return [types.TextContent(type="text", text="Authorization check failed. Please try again.")]

    # STEP D & E & F: Execute tool and handle results
    try:
        result = None
        result_text = ""

        if name == "get_open_purchase_orders":
            result = po_tools.get_open_purchase_orders(
                vendor_name=arguments.get("vendor_name"),
                limit=arguments.get("limit", 50)
            )
            result_text = json.dumps(result, default=str, indent=2)

        elif name == "get_purchase_order_by_number":
            result = po_tools.get_purchase_order_by_number(
                po_number=arguments.get("po_number")
            )
            result_text = json.dumps(result, default=str, indent=2)

        elif name == "approve_purchase_order":
            result = po_tools.approve_purchase_order(
                po_number=arguments.get("po_number")
            )
            result_text = "Purchase order approved successfully" if result else "Failed to approve purchase order"

        elif name == "get_pending_invoices":
            result = invoice_tools.get_pending_invoices(
                limit=arguments.get("limit", 50)
            )
            result_text = json.dumps(result, default=str, indent=2)

        elif name == "approve_invoice":
            result = invoice_tools.approve_invoice(
                invoice_number=arguments.get("invoice_number")
            )
            result_text = "Invoice approved successfully" if result else "Failed to approve invoice"

        elif name == "get_invoices_by_vendor":
            result = invoice_tools.get_invoices_by_vendor(
                vendor_id=arguments.get("vendor_id"),
                limit=arguments.get("limit", 50)
            )
            result_text = json.dumps(result, default=str, indent=2)

        elif name == "get_inventory_levels":
            result = inventory_tools.get_inventory_levels(
                item_name=arguments.get("item_name"),
                limit=arguments.get("limit", 50)
            )
            result_text = json.dumps(result, default=str, indent=2)

        elif name == "get_low_stock_items":
            result = inventory_tools.get_low_stock_items(
                limit=arguments.get("limit", 50)
            )
            result_text = json.dumps(result, default=str, indent=2)

        elif name == "get_invoice_aging_report":
            result = invoice_tools.get_invoice_aging_report()
            result_text = json.dumps(result, default=str, indent=2)

        elif name == "match_invoice_to_po":
            result = invoice_tools.match_invoice_to_po(
                invoice_number=arguments.get("invoice_number")
            )
            result_text = json.dumps(result, default=str, indent=2)

        elif name == "get_vendor_spend_analysis":
            result = po_tools.get_vendor_spend_analysis()
            result_text = json.dumps(result, default=str, indent=2)

        elif name == "get_reorder_report":
            result = inventory_tools.get_reorder_report()
            result_text = json.dumps(result, default=str, indent=2)

        else:
            result_text = f"Unknown tool: {name}"

        # STEP E: Audit Log Success
        audit_logger.log_tool_call(
            user_info=user_info,
            tool_name=name,
            arguments=arguments,
            result="Tool executed successfully",
            success=True
        )

        return [types.TextContent(type="text", text=result_text)]

    except Exception as e:
        # STEP F: Handle tool execution errors
        error_detail = str(e)
        audit_logger.log_tool_call(
            user_info=user_info,
            tool_name=name,
            arguments=arguments,
            result=f"Tool execution failed: {error_detail}",
            success=False
        )
        logger.error(f"Tool execution error for {name}: {e}", exc_info=True)
        return [types.TextContent(type="text", text=f"Tool execution failed: {error_detail}")]


async def main():
    audit_logger.log_server_event(
        "SERVER_START",
        "Oracle ERP MCP Server starting up with JWT auth and RBAC"
    )
    try:
        async with stdio_server() as (read_stream, write_stream):
            await app.run(read_stream, write_stream, app.create_initialization_options())
    finally:
        audit_logger.log_server_event(
            "SERVER_STOP",
            "Oracle ERP MCP Server shutting down"
        )


if __name__ == "__main__":
    asyncio.run(main())