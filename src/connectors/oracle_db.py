"""Oracle Database connector module with improved error handling and lazy driver import."""
from typing import Optional, Any, Dict, List
import os
import logging

logger = logging.getLogger(__name__)


class OracleDBConnector:
    """Connector placeholder for Oracle ERP database.

    The project optionally depends on `oracledb`. Importing it at runtime
    only when a real database connection is attempted avoids import errors
    in development environments where the driver is not installed.
    """

    def __init__(self) -> None:
        self.user: Optional[str] = os.getenv("ORACLE_DB_USER")
        self.password: Optional[str] = os.getenv("ORACLE_DB_PASSWORD")
        self.dsn: Optional[str] = os.getenv("ORACLE_DB_DSN")

        # Connection and driver are created lazily
        self.connection = None
        self._driver = None

    def _ensure_driver(self):
        if self._driver is None:
            try:
                import oracledb as _oracledb
                self._driver = _oracledb
            except Exception as e:
                logger.error("Oracle DB driver not available: %s", e)
                self._driver = None
        return self._driver

    def connect(self) -> bool:
        """Establish connection to Oracle database. Returns True on success."""
        driver = self._ensure_driver()
        if driver is None:
            logger.error("Cannot connect: oracledb driver not installed")
            return False

        if not all([self.user, self.password, self.dsn]):
            logger.error("Missing DB credentials: set ORACLE_DB_USER/PASSWORD/DSN")
            return False

        try:
            self.connection = driver.connect(
                user=self.user,
                password=self.password,
                dsn=self.dsn,
            )
            logger.info("Successfully connected to Oracle database")
            return True
        except Exception as e:
            logger.error("Database connection error: %s", e)
            self.connection = None
            return False

    def disconnect(self) -> None:
        try:
            if self.connection:
                try:
                    self.connection.close()
                except Exception:
                    pass
                self.connection = None
                logger.info("Database connection closed")
        except Exception as e:
            logger.error("Error closing database connection: %s", e)

    def _ensure_connected(self) -> bool:
        if self.connection:
            return True
        return self.connect()

    def execute_query(self, query: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        if not self._ensure_connected():
            logger.error("Cannot execute query: not connected to database")
            return []

        try:
            cursor = self.connection.cursor()
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)

            if not cursor.description:
                cursor.close()
                return []

            columns = [desc[0] for desc in cursor.description]
            rows: List[Dict[str, Any]] = [dict(zip(columns, row)) for row in cursor.fetchall()]
            cursor.close()
            logger.debug("Query executed successfully, returned %d rows", len(rows))
            return rows
        except Exception as e:
            logger.error("Database query error: %s", e)
            return []

    def execute_dml(self, query: str, params: Optional[Dict[str, Any]] = None) -> bool:
        if not self._ensure_connected():
            logger.error("Cannot execute DML: not connected to database")
            return False

        try:
            cursor = self.connection.cursor()
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)

            try:
                self.connection.commit()
            except Exception:
                pass

            cursor.close()
            logger.info("DML executed successfully")
            return True
        except Exception as e:
            logger.error("Database DML error: %s", e)
            try:
                if self.connection:
                    self.connection.rollback()
            except Exception:
                pass
            return False
