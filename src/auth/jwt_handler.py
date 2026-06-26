"""
JWT Authentication Handler for Azure AD.

This module provides JWT token validation and user authentication
using Azure AD as the identity provider.
"""

import logging
import os
from typing import Dict, Optional, Any

import jwt
from jwt import PyJWKClient
from jwt.exceptions import (
    InvalidTokenError,
    InvalidKeyError,
    PyJWTError,
)


# Configure logger for this module
logger = logging.getLogger("jwt_handler")


class JWTHandler:
    """
    Handles JWT token validation using Azure AD.

    This class manages JWT token validation against Azure AD's public keys,
    extracting user information from tokens, and providing authentication
    services for the MCP server.
    """

    def __init__(self):
        """
        Initialize the JWT handler with Azure AD configuration.

        Reads Azure AD credentials from environment variables and sets up
        the JWKS client for token validation.

        Raises:
            ValueError: If required Azure AD environment variables are not set.
        """
        self.tenant_id = os.getenv("AZURE_TENANT_ID")
        self.client_id = os.getenv("AZURE_CLIENT_ID")

        if not self.tenant_id:
            raise ValueError("AZURE_TENANT_ID environment variable is not set")
        if not self.client_id:
            raise ValueError("AZURE_CLIENT_ID environment variable is not set")

        # Construct JWKS URI - use custom if provided, otherwise use default
        custom_jwks_uri = os.getenv("AZURE_JWKS_URI")
        if custom_jwks_uri:
            self.jwks_uri = custom_jwks_uri
        else:
            self.jwks_uri = (
                f"https://login.microsoftonline.com/{self.tenant_id}/discovery/v2.0/keys"
            )

        # Construct expected issuer
        self.expected_issuer = (
            f"https://login.microsoftonline.com/{self.tenant_id}/v2.0"
        )
        self.expected_issuers = [
            self.expected_issuer,
            f"https://sts.windows.net/{self.tenant_id}/",
            f"https://sts.windows.net/{self.tenant_id}",
        ]

        # Initialize JWKS client for fetching Azure AD public keys
        try:
            self.jwks_client = PyJWKClient(self.jwks_uri)
            logger.info("JWT Handler initialized successfully")
            logger.debug(f"JWKS URI: {self.jwks_uri}")
            logger.debug(f"Expected Issuer: {self.expected_issuer}")
        except Exception as e:
            logger.error(f"Failed to initialize JWKS client: {e}")
            raise

    def validate_token(self, token: str) -> Dict[str, Any]:
        """
        Validate a JWT token from Azure AD and extract user information.

        This method performs comprehensive token validation including:
        - Token presence and format checks
        - Signature verification using Azure AD public keys
        - Token expiration validation
        - Audience and issuer validation

        Args:
            token: The JWT token string to validate.

        Returns:
            A dictionary containing:
                - sub: Subject claim (unique user identifier)
                - username: Preferred username or email
                - name: User's display name
                - groups: User's group memberships
                - exp: Token expiration timestamp
                - raw_payload: The complete decoded token payload

        Raises:
            ValueError: If token is None or empty.
            InvalidTokenError: If token signature cannot be verified or is invalid.
            PyJWTError: If token decoding fails for other reasons.
        """
        # STEP A: Check token is not None and not empty
        if not token or token.strip() == "":
            raise ValueError("No JWT token provided")

        try:
            # STEP B: Get the signing key from Azure AD JWKS endpoint
            try:
                signing_key = self.jwks_client.get_signing_key_from_jwt(token)
                logger.debug("Successfully retrieved signing key from Azure AD")
            except InvalidKeyError as e:
                raise InvalidTokenError(
                    f"Failed to fetch signing key from Azure AD: {e}"
                )

            # STEP C: Decode and validate the token
            try:
                payload = jwt.decode(
                    token,
                    signing_key.key,
                    algorithms=["RS256"],
                    audience=[self.client_id, f"api://{self.client_id}"],
                    issuer=self.expected_issuers,
                    options={"verify_exp": True},
                )
            except jwt.InvalidTokenError as e:
                raise InvalidTokenError(f"Token validation failed: {e}")

            # STEP D: Extract user information from decoded payload
            sub = payload.get("sub", "unknown")
            username = (
                payload.get("preferred_username")
                or payload.get("upn")
                or payload.get("email")
                or sub
            )
            name = payload.get("name", username)
            groups = payload.get("groups", [])
            exp = payload.get("exp", 0)

            # STEP E: Log successful validation
            logger.info(
                f"Token validated successfully for user: {username}, groups: {groups}"
            )

            # STEP F: Return user information dictionary
            return {
                "sub": sub,
                "username": username,
                "name": name,
                "groups": groups,
                "exp": exp,
                "raw_payload": payload,
            }

        except (InvalidTokenError, PyJWTError) as e:
            logger.error(f"Token validation error: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error during token validation: {e}")
            raise

    def extract_token_from_env(self) -> str:
        """
        Extract JWT token from environment variables.

        Retrieves the MCP_JWT_TOKEN environment variable which should contain
        a valid Azure AD JWT token.

        Returns:
            The JWT token string.

        Raises:
            ValueError: If MCP_JWT_TOKEN is not set or is empty.
        """
        token = os.getenv("MCP_JWT_TOKEN", "").strip()

        if not token:
            raise ValueError(
                "MCP_JWT_TOKEN not found in environment. "
                "Please set a valid Azure AD JWT token."
            )

        logger.debug("JWT token extracted from environment")
        return token

    def get_current_user(self) -> Dict[str, Any]:
        """
        Get the current authenticated user's information.

        This is the main method that retrieves the JWT token from the environment
        and validates it, returning the current user's information.

        Returns:
            A dictionary containing the user's information (see validate_token for details).

        Raises:
            ValueError: If token environment variable is not set.
            InvalidTokenError: If token validation fails.
        """
        try:
            token = self.extract_token_from_env()
            user_info = self.validate_token(token)
            logger.info(f"Current user retrieved: {user_info['username']}")
            return user_info
        except ValueError as e:
            logger.error(f"Token extraction error: {e}")
            raise
        except (InvalidTokenError, PyJWTError) as e:
            logger.error(f"Token validation error: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error retrieving current user: {e}")
            raise


# Module-level initialization
jwt_handler: Optional[JWTHandler] = None

try:
    jwt_handler = JWTHandler()
except ValueError as e:
    logger.warning(f"JWT Handler initialization deferred - Azure AD not configured: {e}")
    jwt_handler = None
except Exception as e:
    logger.warning(f"JWT Handler initialization failed: {e}")
    jwt_handler = None
