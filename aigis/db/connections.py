"""Database connection discovery for PostGIS, GeoPackage, and SpatiaLite."""

import logging
import os
import re
from typing import Optional

from qgis.core import QgsProviderRegistry, QgsWkbTypes

from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec

DB_PROVIDERS = ("postgres", "ogr", "spatialite")


def _mask_password(uri: str) -> str:
    return re.sub(r"password='[^']*'|password=\S+", "password=***", str(uri))


def get_db_connection(
    connection: Optional[str] = None,
    provider: Optional[str] = None,
    database_path: Optional[str] = None,
):
    """Open a QgsAbstractDatabaseProviderConnection from saved name or file path."""
    reg = QgsProviderRegistry.instance()
    if database_path:
        path = str(database_path).strip()
        if not os.path.isfile(path):
            raise ToolError(f"Database file not found: {path}")
        ext = os.path.splitext(path)[1].lower()
        prov = (provider or ("spatialite" if ext in (".sqlite", ".db") else "ogr")).strip().lower()
        md = reg.providerMetadata(prov)
        if md is None:
            raise ToolError(f"Provider metadata not available for '{prov}'.")
        return md.createConnection(path, {})

    conn_name = (connection or "").strip()
    if not conn_name:
        raise ToolError("Provide either 'connection' (saved name) or 'database_path'.")

    search_provs = [provider.strip().lower()] if provider else list(DB_PROVIDERS)
    for prov in search_provs:
        md = reg.providerMetadata(prov)
        if md is None:
            continue
        conns = md.connections()
        if conn_name in conns:
            return conns[conn_name]

    raise ToolError(f"Database connection '{conn_name}' not found.")


def register_connection_tools(registry: ToolRegistry) -> None:
    """Register list_db_connections and list_db_tables tools."""

    def list_db_connections(_args: dict) -> dict:
        reg = QgsProviderRegistry.instance()
        items = []
        for prov in DB_PROVIDERS:
            md = reg.providerMetadata(prov)
            if md is None:
                continue
            try:
                conns = md.connections()
            except Exception as exc:
                logging.getLogger(__name__).debug("Failed reading DB connections for %s: %s", prov, exc)
                continue
            for name, conn in conns.items():
                items.append(
                    {
                        "name": name,
                        "provider": prov,
                        "uri": _mask_password(conn.uri()),
                    }
                )
        return {"count": len(items), "connections": items}

    def list_db_tables(args: dict) -> dict:
        conn = get_db_connection(
            connection=args.get("connection"),
            provider=args.get("provider"),
            database_path=args.get("database_path"),
        )
        schema = (args.get("schema") or "").strip()
        tables = conn.tables(schema) if schema else conn.tables()
        result = []
        for tbl in tables:
            geom_col = tbl.geometryColumn() if hasattr(tbl, "geometryColumn") else ""
            wkb = (
                QgsWkbTypes.displayString(tbl.wkbType())
                if hasattr(tbl, "wkbType")
                else ""
            )
            result.append(
                {
                    "table_name": tbl.tableName(),
                    "schema": tbl.schema() if hasattr(tbl, "schema") else "",
                    "geometry_column": geom_col,
                    "geometry_type": wkb,
                }
            )
        return {"count": len(result), "tables": result}

    registry.register(
        ToolSpec(
            name="list_db_connections",
            description="List saved PostGIS, GeoPackage, and SpatiaLite connections in QGIS (passwords masked).",
            input_schema={"type": "object", "properties": {}},
            handler=list_db_connections,
            risk=ToolRisk.READ,
            toolset="database",
        )
    )
    registry.register(
        ToolSpec(
            name="list_db_tables",
            description="List tables and geometry columns in a saved DB connection or a local .gpkg/.sqlite file.",
            input_schema={
                "type": "object",
                "properties": {
                    "connection": {"type": "string"},
                    "provider": {"type": "string"},
                    "database_path": {"type": "string"},
                    "schema": {"type": "string"},
                },
            },
            handler=list_db_tables,
            risk=ToolRisk.READ,
            toolset="database",
        )
    )
