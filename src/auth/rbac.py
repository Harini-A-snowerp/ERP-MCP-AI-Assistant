"""
Role-Based Access Control (RBAC) Handler.

This module provides group-based role and access control for the Oracle ERP MCP Server.
It manages user group memberships and tool permissions based on Azure AD group assignments.
"""

import logging
import os
from typing import Dict, List, Optional, Any

import yaml


# Configure logger for this module
logger = logging.getLogger("rbac_handler")


class RBACHandler:
    """
    Manages Role-Based Access Control using Azure AD groups.

    This class handles the mapping of Azure AD group memberships to allowed tools
    and provides permission checking for the MCP server.
    """

    def __init__(self):
        """
        Initialize the RBAC handler by loading roles configuration.

        Reads the roles configuration from a YAML file and environment variables,
        then sets up the role-to-permissions mapping for authorization checks.

        Raises:
            Exception: If roles configuration file cannot be loaded.
        """
        # Read ROLES_CONFIG path from environment or use default
        roles_config_path = os.getenv("ROLES_CONFIG", "config/roles.yaml")

        try:
            # Load the YAML configuration file
            with open(roles_config_path, "r") as f:
                config = yaml.safe_load(f)
                self.roles = config.get("roles", {})
            logger.info(f"Loaded roles configuration from {roles_config_path}")
        except FileNotFoundError:
            logger.error(f"Roles configuration file not found: {roles_config_path}")
            self.roles = {}
            return
        except Exception as e:
            logger.error(f"Failed to load roles configuration: {e}")
            self.roles = {}
            return

        # Replace placeholder keys with actual Azure AD Group Object IDs from environment
        self._replace_group_id_placeholders()

        logger.info(f"RBAC Handler initialized with {len(self.roles)} role mappings")

    def _replace_group_id_placeholders(self) -> None:
        """
        Replace placeholder group IDs in roles config with actual Azure AD Object IDs.

        This method reads environment variables for group Object IDs and replaces
        the corresponding placeholder keys in the roles dictionary.
        """
        # Mapping of placeholder keys to environment variable names
        placeholder_mapping = {
            "FINANCE_APPROVERS_GROUP_ID": "FINANCE_APPROVERS_GROUP_ID",
            "INVENTORY_USERS_GROUP_ID": "INVENTORY_USERS_GROUP_ID",
            "PROCUREMENT_TEAM_GROUP_ID": "PROCUREMENT_TEAM_GROUP_ID",
        }

        # Process each placeholder
        for placeholder_key, env_var_name in placeholder_mapping.items():
            if placeholder_key in self.roles:
                # Get the actual group Object ID from environment
                actual_group_id = os.getenv(env_var_name)

                if actual_group_id:
                    # Replace the placeholder key with the actual group ID
                    role_config = self.roles.pop(placeholder_key)
                    self.roles[actual_group_id] = role_config
                    logger.debug(
                        f"Replaced placeholder {placeholder_key} with actual group ID"
                    )
                else:
                    logger.warning(
                        f"Environment variable {env_var_name} not set, "
                        f"keeping placeholder {placeholder_key}"
                    )

    def get_allowed_tools(self, user_groups: List[str]) -> List[str]:
        """
        Get list of allowed tools for a user based on their group memberships.

        Takes a list of Azure AD group Object IDs and returns all tools that
        the user is allowed to access by combining permissions from all groups.

        Args:
            user_groups: List of Azure AD Group Object IDs the user belongs to.

        Returns:
            Deduplicated list of tool names the user is allowed to use.
            Returns empty list if user belongs to no recognized groups.

        Example:
            user_groups = ["group-id-1", "group-id-2"]
            → Returns ["tool1", "tool2", "tool3", ...] (deduplicated)
        """
        allowed_tools_set = set()

        if not user_groups:
            logger.debug("No user groups provided, returning empty tool list")
            return []

        for group_id in user_groups:
            if group_id in self.roles:
                role_config = self.roles[group_id]
                tools = role_config.get("allowed_tools", [])
                allowed_tools_set.update(tools)
                role_name = role_config.get("role_name", "Unknown")
                logger.debug(
                    f"Group {group_id} ({role_name}) grants tools: {tools}"
                )

        allowed_tools = sorted(list(allowed_tools_set))
        logger.info(
            f"User groups {user_groups} granted access to {len(allowed_tools)} tools"
        )

        return allowed_tools

    def has_permission(self, user_groups: List[str], tool_name: str) -> bool:
        """
        Check if a user has permission to access a specific tool.

        Determines whether the user, based on their group memberships,
        is allowed to use the specified tool.

        Args:
            user_groups: List of Azure AD Group Object IDs the user belongs to.
            tool_name: Name of the tool to check permission for.

        Returns:
            True if user is allowed to access the tool, False otherwise.
        """
        allowed_tools = self.get_allowed_tools(user_groups)
        has_access = tool_name in allowed_tools

        access_status = "GRANTED" if has_access else "DENIED"
        logger.debug(
            f"User groups {user_groups} → tool {tool_name} → {access_status}"
        )

        return has_access

    def get_user_role_names(self, user_groups: List[str]) -> List[str]:
        """
        Get human-readable role names for a user's groups.

        Returns the role_name values for all user groups that are recognized
        in the roles configuration.

        Args:
            user_groups: List of Azure AD Group Object IDs the user belongs to.

        Returns:
            List of role names (e.g., ["FinanceApprovers", "Admin"]).
            Returns empty list if no groups match.

        Example:
            user_groups = ["group-id-123", "group-id-456"]
            → Returns ["FinanceApprovers", "InventoryUsers"]
        """
        role_names = []

        for group_id in user_groups:
            if group_id in self.roles:
                role_name = self.roles[group_id].get("role_name", "Unknown")
                role_names.append(role_name)

        logger.debug(f"User groups {user_groups} map to roles: {role_names}")
        return role_names

    def filter_tools_for_user(
        self, user_groups: List[str], all_tools: List[Any]
    ) -> List[Any]:
        """
        Filter a list of tool objects to only those the user is allowed to access.

        Takes a list of tool objects (each with a .name attribute) and returns
        only the tools that the user is permitted to use.

        Args:
            user_groups: List of Azure AD Group Object IDs the user belongs to.
            all_tools: List of tool objects with .name attributes.

        Returns:
            Filtered list of tool objects the user can access.

        Example:
            user_groups = ["group-id-123"]
            all_tools = [tool1, tool2, tool3, ...]  # Each has .name attribute
            → Returns only tools the user's groups grant access to
        """
        allowed_tools = self.get_allowed_tools(user_groups)
        filtered_tools = [
            tool for tool in all_tools if tool.name in allowed_tools
        ]

        logger.info(
            f"Filtered {len(all_tools)} tools to {len(filtered_tools)} "
            f"tools for user with groups {user_groups}"
        )

        return filtered_tools


# Module-level initialization
rbac_handler: Optional[RBACHandler] = None

try:
    rbac_handler = RBACHandler()
except FileNotFoundError as e:
    logger.warning(f"RBAC Handler initialization deferred - config file not found: {e}")
    rbac_handler = None
except Exception as e:
    logger.warning(f"RBAC Handler initialization failed: {e}")
    rbac_handler = None
