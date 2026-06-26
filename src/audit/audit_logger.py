"""
Audit Logging Module for Oracle ERP MCP Server.

This module provides comprehensive audit logging for all tool invocations,
authentication events, and access control decisions.
"""

import json
import logging
import os
from datetime import datetime
from typing import Dict, Optional, List, Any


class AuditLogger:
    """
    Handles audit logging for the Oracle ERP MCP Server.

    This class manages audit trail logging for tool invocations, access control
    decisions, and authentication events. Logs are written to both file and console
    in a standardized pipe-separated format for easy parsing and analysis.
    """

    def __init__(self):
        """
        Initialize the audit logger with file and console handlers.

        Sets up a dedicated audit logger with both file and console output handlers.
        Creates the logs directory if it does not exist. Each log line follows a
        standardized format for easy parsing:
        {timestamp} | {user} | {roles} | {tool} | {result} | {details}

        Raises:
            Exception: If logger initialization fails.
        """
        # Read configuration from environment variables
        self.audit_log_file = os.getenv("AUDIT_LOG_FILE", "logs/audit.log")
        self.audit_log_level = os.getenv("AUDIT_LOG_LEVEL", "INFO")

        # Create logs directory if it doesn't exist
        log_dir = os.path.dirname(self.audit_log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)

        # Create dedicated audit logger
        self.audit_logger = logging.getLogger("audit")
        self.audit_logger.setLevel(logging.INFO)
        self.audit_logger.propagate = False

        # Remove any existing handlers to avoid duplicates
        for handler in self.audit_logger.handlers[:]:
            self.audit_logger.removeHandler(handler)

        # Define the log format: timestamp | user | roles | tool | result | details
        log_format = logging.Formatter(
            fmt="%(message)s"
        )

        # Handler 1: File Handler (append mode)
        try:
            file_handler = logging.FileHandler(
                self.audit_log_file,
                mode="a",
                encoding="utf-8"
            )
            file_handler.setLevel(logging.DEBUG)
            file_handler.setFormatter(log_format)
            self.audit_logger.addHandler(file_handler)
        except Exception as e:
            logging.error(f"Failed to initialize file handler for audit logging: {e}")
            raise

        # Handler 2: Console Handler (stdout)
        try:
            console_handler = logging.StreamHandler()
            console_handler.setLevel(logging.DEBUG)
            console_handler.setFormatter(log_format)
            self.audit_logger.addHandler(console_handler)
        except Exception as e:
            logging.error(f"Failed to initialize console handler for audit logging: {e}")
            raise

    def _format_timestamp(self) -> str:
        """
        Get current timestamp in the required format.

        Returns:
            Timestamp string in format: YYYY-MM-DD HH:MM:SS
        """
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _format_roles(self, roles: List[str]) -> str:
        """
        Format roles list into a comma-separated string.

        Args:
            roles: List of role names.

        Returns:
            Comma-separated roles string, or "no_role_assigned" if empty.
        """
        if not roles or len(roles) == 0:
            return "no_role_assigned"
        return ",".join(roles)

    def log_tool_call(
        self,
        user_info: Dict[str, Any],
        tool_name: str,
        arguments: Dict[str, Any],
        result: str,
        success: bool
    ) -> None:
        """
        Log a tool invocation with results.

        Logs every tool call with the user's identity, roles, tool name, success status,
        and result details. Arguments are logged separately at DEBUG level to keep
        the main audit line clean.

        Args:
            user_info: Dictionary from JWT handler containing username, groups, etc.
            tool_name: Name of the MCP tool that was called.
            arguments: Dictionary of arguments passed to the tool.
            result: Short description of the result (e.g., "returned 2 records").
            success: True if tool succeeded, False if it failed.

        Example:
            user_info = {"username": "harini@company.com", "role_names": ["FinanceApprovers"]}
            log_tool_call(user_info, "get_pending_invoices", {}, "returned 2 records", True)
            → Logs: "2024-11-30 09:15:22 | harini@company.com | FinanceApprovers | 
                     get_pending_invoices | SUCCESS | returned 2 records"
        """
        # Extract user information
        username = user_info.get("username", "unknown")
        roles = user_info.get("role_names", [])
        roles_str = self._format_roles(roles)

        # Determine status
        status = "SUCCESS" if success else "FAILURE"

        # Build main audit log line
        timestamp = self._format_timestamp()
        log_line = (
            f"{timestamp} | {username} | {roles_str} | "
            f"{tool_name} | {status} | {result}"
        )

        # Write main log entry
        self.audit_logger.info(log_line)

        # Log arguments at DEBUG level (separate line to keep main log clean)
        if arguments:
            try:
                args_json = json.dumps(arguments, default=str)
                self.audit_logger.debug(f"  ARGS: {args_json}")
            except Exception as e:
                self.audit_logger.debug(f"  ARGS: [Unable to serialize: {e}]")

    def log_access_denied(
        self,
        user_info: Dict[str, Any],
        tool_name: str,
        reason: str
    ) -> None:
        """
        Log an access denied event when user lacks permission for a tool.

        Called when a user attempts to invoke a tool they do not have permission to use.
        Logged at WARNING level to make it stand out in audit trails.

        Args:
            user_info: Dictionary from JWT handler containing username, groups, etc.
            tool_name: Name of the tool the user tried to access.
            reason: Explanation of why access was denied 
                   (e.g., "Role FinanceViewers not permitted").

        Example:
            user_info = {"username": "rahul@company.com", "role_names": ["InventoryUsers"]}
            log_access_denied(user_info, "approve_invoice", 
                            "Role InventoryUsers not permitted for this tool")
            → Logs: "2024-11-30 10:02:11 | rahul@company.com | InventoryUsers | 
                     approve_invoice | ACCESS_DENIED | Role InventoryUsers not permitted..."
        """
        # Extract user information
        username = user_info.get("username", "unknown")
        roles = user_info.get("role_names", [])
        roles_str = self._format_roles(roles)

        # Build access denied log line
        timestamp = self._format_timestamp()
        log_line = (
            f"{timestamp} | {username} | {roles_str} | "
            f"{tool_name} | ACCESS_DENIED | {reason}"
        )

        # Log at WARNING level
        self.audit_logger.warning(log_line)

    def log_auth_failure(
        self,
        reason: str,
        token_preview: str = ""
    ) -> None:
        """
        Log an authentication failure event.

        Called when JWT validation fails completely. Logged at ERROR level
        to highlight authentication issues.

        Args:
            reason: Explanation of authentication failure 
                   (e.g., "Token expired", "Invalid signature").
            token_preview: Optional first 20 characters of token for debugging.

        Example:
            log_auth_failure("Token expired")
            → Logs: "2024-11-30 11:00:00 | UNKNOWN | no_role | AUTH | 
                     AUTH_FAILED | Token expired"
        """
        # Build authentication failure log line
        timestamp = self._format_timestamp()
        log_line = (
            f"{timestamp} | UNKNOWN | no_role | "
            f"AUTH | AUTH_FAILED | {reason}"
        )

        # Log at ERROR level
        self.audit_logger.error(log_line)

        # Log token preview at DEBUG level if provided
        if token_preview:
            self.audit_logger.debug(f"  TOKEN_PREVIEW: {token_preview}")

    def log_server_event(
        self,
        event: str,
        details: str = ""
    ) -> None:
        """
        Log a general server event (startup, shutdown, etc.).

        Called for system-level events that are not user-specific or tool-related.
        Useful for tracking server lifecycle and system state changes.

        Args:
            event: Event name (e.g., "SERVER_START", "SERVER_SHUTDOWN", "CONFIG_LOADED").
            details: Optional additional details about the event.

        Example:
            log_server_event("SERVER_START", "Oracle ERP MCP Server starting up")
            → Logs: "2024-11-30 09:15:00 | SYSTEM | system | SERVER_START | 
                     INFO | Oracle ERP MCP Server starting up"
        """
        # Build server event log line
        timestamp = self._format_timestamp()
        log_line = (
            f"{timestamp} | SYSTEM | system | "
            f"{event} | INFO | {details}"
        )

        # Log at INFO level
        self.audit_logger.info(log_line)


# Module-level initialization
audit_logger: Optional[AuditLogger] = None

try:
    audit_logger = AuditLogger()
except Exception as e:
    logging.warning(f"Audit Logger initialization failed: {e}")
    audit_logger = None
