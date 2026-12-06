"""SQL classification, read-only query, and transactional write with backup."""

import logging
import re
import time

from qgis.core import QgsAbstractDatabaseProviderConnection, QgsProject

from ..tools.core_read import _to_jsonable
from ..tools.journal import TaskJournal
from ..tools.registry import ToolError, ToolRegistry, ToolRisk, ToolSpec
from .connections import get_db_connection

_COMMENT_RE = re.compile(r"--[^\n]*|/\*[\s\S]*?\*/")
_IDENT_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")
_LOGGER = logging.getLogger(__name__)


def _quote_ident(name: str) -> str:
    if not _IDENT_RE.match(name or ""):
        raise ToolError(f"Invalid SQL identifier '{name}'.")
    return '"' + name.replace('"', '""') + '"'


def classify_sql(sql: str) -> str:
    """Classify SQL as 'read', 'write', or 'multi' (multiple statements)."""
    stripped = _COMMENT_RE.sub(" ", sql or "").strip()
    if not stripped:
        raise ToolError("SQL statement is empty.")

    parts = [p.strip() for p in stripped.split(";") if p.strip()]
    if len(parts) > 1:
        return "multi"

    first_word = parts[0].split(None, 1)[0].upper()
    if first_word in ("SELECT", "WITH", "EXPLAIN", "PRAGMA"):
        return "read"
    return "write"


def _extract_write_target(sql: str) -> tuple[str, str]:
    """Return (op, table_name) for UPDATE/DELETE/INSERT/CREATE TABLE."""
    cleaned = _COMMENT_RE.sub(" ", sql or "").strip().rstrip(";").strip()
    m = re.match(
        r"^(UPDATE)\s+([\"`\[]?[\w.]+[\"`\]]?)", cleaned, re.IGNORECASE
    )
    if m:
        return "DML", m.group(2).strip('"`[]')
    m = re.match(
        r"^(?:DELETE\s+FROM|INSERT\s+INTO)\s+([\"`\[]?[\w.]+[\"`\]]?)",
        cleaned,
        re.IGNORECASE,
    )
    if m:
        return "DML", m.group(1).strip('"`[]')
    m = re.match(
        r"^CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\"`\[]?[\w.]+[\"`\]]?)",
        cleaned,
        re.IGNORECASE,
    )
    if m:
        return "CREATE", m.group(1).strip('"`[]')
    return "DDL", ""


def _refresh_related_layers(database_path: str) -> None:
    if not database_path:
        return
    norm = database_path.replace("\\", "/").lower()
    for lyr in QgsProject.instance().mapLayers().values():
        if norm in str(lyr.source()).replace("\\", "/").lower():
            try:
                lyr.reload()
            except Exception as exc:
                _LOGGER.debug("Failed to reload layer after SQL write: %s", exc)
            lyr.triggerRepaint()


def register_sql_tools(registry: ToolRegistry, journal: TaskJournal) -> None:
    """Register query_sql and execute_sql_write tools."""

    def query_sql(args: dict) -> dict:
        sql = (args.get("sql") or "").strip()
        kind = classify_sql(sql)
        if kind != "read":
            raise ToolError(
                f"query_sql only allows read-only SELECT/WITH/EXPLAIN statements (got '{kind}'). "
                "Use execute_sql_write for modifications."
            )

        conn = get_db_connection(
            connection=args.get("connection"),
            provider=args.get("provider"),
            database_path=args.get("database_path"),
        )
        load_as_layer = bool(args.get("load_as_layer", False))
        layer_name = (args.get("layer_name") or "sql_result").strip()

        if load_as_layer:
            try:
                opts = QgsAbstractDatabaseProviderConnection.SqlVectorLayerOptions()
                opts.sql = sql.rstrip(";")
                opts.layerName = layer_name
                lyr = conn.createSqlVectorLayer(opts)
                if not lyr.isValid():
                    raise ToolError(f"SQL layer '{layer_name}' is invalid.")
                QgsProject.instance().addMapLayer(lyr)
                lid = lyr.id()
                journal.record(
                    f"Remove SQL layer '{layer_name}'",
                    lambda layer_id=lid: QgsProject.instance().removeMapLayer(layer_id),
                )
                return {
                    "loaded_layer": {"id": lid, "name": lyr.name()},
                }
            except ToolError:
                raise
            except Exception as exc:
                raise ToolError(f"createSqlVectorLayer failed: {exc}") from exc

        res = conn.executeSql(sql.rstrip(";"))
        cols = list(res.columns()) if hasattr(res, "columns") else []
        rows_raw = res.rows() if hasattr(res, "rows") else list(res)
        rows = [_to_jsonable(list(r)) for r in rows_raw[:200]]
        return {
            "columns": cols,
            "row_count": len(rows),
            "rows": rows,
            "truncated": len(rows_raw) > 200,
        }

    def execute_sql_write(args: dict) -> dict:
        sql = (args.get("sql") or "").strip()
        kind = classify_sql(sql)
        if kind == "multi":
            raise ToolError("Multiple SQL statements in one call are not allowed.")

        conn = get_db_connection(
            connection=args.get("connection"),
            provider=args.get("provider"),
            database_path=args.get("database_path"),
        )

        op, target = _extract_write_target(sql)
        undo_available = False
        bak_name = ""

        if op == "DML" and target:
            bak_name = f"aigis_bak_{int(time.time() * 1000)}_{target.split('.')[-1]}"
            conn.executeSql(
                " ".join(
                    ("CREATE", "TABLE", _quote_ident(bak_name), "AS", "SELECT", "*", "FROM", _quote_ident(target))
                )
            )
            undo_available = True
        elif op == "CREATE" and target:
            undo_available = True

        try:
            conn.executeSql(sql.rstrip(";"))
        except Exception as exc:
            if bak_name:
                try:
                    conn.executeSql(" ".join(("DROP", "TABLE", "IF", "EXISTS", _quote_ident(bak_name))))
                except Exception as drop_exc:
                    _LOGGER.debug("Failed to clean up SQL backup table: %s", drop_exc)
            raise ToolError(f"SQL execution failed: {exc}") from exc

        if op == "DML" and bak_name:
            def _undo_dml(c=conn, tbl=target, bak=bak_name):
                c.executeSql(" ".join(("DELETE", "FROM", _quote_ident(tbl))))
                c.executeSql(
                    " ".join(("INSERT", "INTO", _quote_ident(tbl), "SELECT", "*", "FROM", _quote_ident(bak)))
                )
                c.executeSql(" ".join(("DROP", "TABLE", _quote_ident(bak))))

            journal.record(f"Restore table '{target}' from backup", _undo_dml)
        elif op == "CREATE" and target:
            journal.record(
                f"Drop created table '{target}'",
                lambda c=conn, tbl=target: c.executeSql(f'DROP TABLE IF EXISTS "{tbl}"'),
            )

        _refresh_related_layers(args.get("database_path") or "")
        return {
            "executed": True,
            "operation": op,
            "target": target,
            "undo_available": undo_available,
        }

    registry.register(
        ToolSpec(
            name="query_sql",
            description="Run a read-only SELECT/WITH/EXPLAIN SQL query against a PostGIS, GeoPackage, or SpatiaLite database.",
            input_schema={
                "type": "object",
                "properties": {
                    "sql": {"type": "string"},
                    "connection": {"type": "string"},
                    "provider": {"type": "string"},
                    "database_path": {"type": "string"},
                    "load_as_layer": {"type": "boolean"},
                    "layer_name": {"type": "string"},
                },
                "required": ["sql"],
            },
            handler=query_sql,
            risk=ToolRisk.READ,
            toolset="database",
        )
    )
    registry.register(
        ToolSpec(
            name="execute_sql_write",
            description=(
                "Execute a single DML/DDL SQL statement (UPDATE, DELETE, INSERT, "
                "CREATE TABLE, ALTER, DROP) on a database with automatic table backup "
                "for DML/CREATE undo."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "sql": {"type": "string"},
                    "connection": {"type": "string"},
                    "provider": {"type": "string"},
                    "database_path": {"type": "string"},
                },
                "required": ["sql"],
            },
            handler=execute_sql_write,
            risk=ToolRisk.DESTRUCTIVE,
            toolset="database",
        )
    )
