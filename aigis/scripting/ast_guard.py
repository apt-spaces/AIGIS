"""AST-based static safety guard for LLM-generated PyQGIS scripts."""

import ast

BANNED_MODULES = frozenset(
    {
        "subprocess",
        "socket",
        "ctypes",
        "multiprocessing",
        "importlib",
        "winreg",
        "requests",
        "urllib",
        "http",
        "ftplib",
        "smtplib",
        "telnetlib",
        "asyncio",
    }
)

BANNED_OS_CALLS = (
    "system",
    "popen",
    "remove",
    "unlink",
    "rmdir",
    "removedirs",
    "kill",
)

BANNED_SHUTIL_CALLS = frozenset({"rmtree", "move"})

BANNED_BUILTINS = frozenset(
    {"eval", "exec", "compile", "__import__", "globals", "breakpoint"}
)

BANNED_DUNDERS = frozenset(
    {
        "__subclasses__",
        "__globals__",
        "__builtins__",
        "__code__",
        "__bases__",
        "__mro__",
    }
)

READONLY_ALLOWED_MODULES = frozenset(
    {
        "math",
        "statistics",
        "collections",
        "itertools",
        "functools",
        "re",
        "json",
        "datetime",
        "decimal",
        "typing",
        "qgis",
        "PyQt5",
        "PyQt6",
    }
)

DESTRUCTIVE_PYQGIS_METHODS = frozenset(
    {
        "deleteFeature",
        "deleteFeatures",
        "deleteSelectedFeatures",
        "deleteAttribute",
        "deleteAttributes",
        "deleteField",
        "deleteShapeFile",
        "deleteVectorFile",
        "truncate",
        "dropTable",
        "executeSql",
        "execSql",
        "remove",
        "removeRecursively",
        "unlink",
        "rmdir",
        "removedirs",
        "rmtree",
        "write_text",
        "write_bytes",
    }
)

MUTATING_PYQGIS_METHODS = DESTRUCTIVE_PYQGIS_METHODS | frozenset(
    {
        "removeMapLayer",
        "removeMapLayers",
        "removeAllMapLayers",
        "addMapLayer",
        "addMapLayers",
        "clear",
        "write",
        "writelines",
        "write_text",
        "write_bytes",
        "save",
        "create",
        "run",
        "runAndLoadResults",
        "startEditing",
        "commitChanges",
        "rollBack",
        "edit",
        "addFeature",
        "addFeatures",
        "changeAttributeValue",
        "changeAttributeValues",
        "changeGeometry",
        "changeGeometries",
        "addAttribute",
        "addAttributes",
        "renameAttribute",
        "updateFeature",
        "updateFields",
        "fastInsertFeatures",
        "writeAsVectorFormat",
        "writeAsVectorFormatV2",
        "writeAsVectorFormatV3",
        "exportToPdf",
        "exportToImage",
        "exportToSvg",
        "executeSql",
        "execSql",
        "setCrs",
        "setSubsetString",
        "setName",
        "setRenderer",
        "setLabeling",
        "setLabelsEnabled",
        "setOpacity",
        "loadNamedStyle",
        "saveNamedStyle",
        "saveDefaultStyle",
        "move",
        "rename",
        "replace",
        "mkdir",
        "makedirs",
    }
)


def _extract_open_mode(call_node: ast.Call) -> str | None:
    """Return literal mode string passed to open(), '' if omitted, or None if dynamic."""
    mode_node = None
    if len(call_node.args) >= 2:
        mode_node = call_node.args[1]
    else:
        for kw in call_node.keywords:
            if kw.arg == "mode":
                mode_node = kw.value
                break
    if mode_node is None:
        return "r"
    if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
        return mode_node.value
    return None


def is_readonly_pyqgis_script(code: str) -> bool:
    """Return True if *code* is a pure read/inspect/print PyQGIS script with no writes or side effects."""
    raw = (code or "").strip()
    if not raw or check_code(raw):
        return False
    try:
        tree = ast.parse(raw)
    except SyntaxError:
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top not in READONLY_ALLOWED_MODULES:
                    return False
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".", 1)[0]
            if top not in READONLY_ALLOWED_MODULES:
                return False
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                if func.id == "open":
                    mode = _extract_open_mode(node)
                    if mode is None or any(ch in mode for ch in ("w", "a", "x", "+")):
                        return False
                elif func.id == "edit":
                    return False
            elif isinstance(func, ast.Attribute):
                if func.attr in MUTATING_PYQGIS_METHODS:
                    return False
    return True


def is_destructive_pyqgis_script(code: str) -> bool:
    """Return True when *code* performs permanent disk/data deletion, overwrite, or AST violations."""
    raw = (code or "").strip()
    if not raw:
        return False
    if check_code(raw):
        return True
    try:
        tree = ast.parse(raw)
    except SyntaxError:
        return True

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id == "open":
                mode = _extract_open_mode(node)
                if mode is None or any(ch in mode for ch in ("w", "x", "a", "+")):
                    return True
            elif isinstance(func, ast.Attribute):
                if func.attr in DESTRUCTIVE_PYQGIS_METHODS:
                    return True
    return False


def is_turbo_safe_pyqgis_script(code: str) -> bool:
    """Return True when *code* is valid, AST-safe, and free of permanent disk/data deletion."""
    raw = (code or "").strip()
    if not raw:
        return False
    if check_code(raw):
        return False
    return not is_destructive_pyqgis_script(raw)


def check_code(code: str) -> list[str]:
    """Return a list of security policy violations in *code* (empty if safe)."""
    try:
        tree = ast.parse(code or "")
    except SyntaxError as exc:
        return [f"SyntaxError at line {exc.lineno}: {exc.msg}"]

    violations: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".", 1)[0]
                if top in BANNED_MODULES:
                    violations.append(
                        f"Line {node.lineno}: import of '{alias.name}' is blocked."
                    )
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".", 1)[0]
            if mod in BANNED_MODULES:
                violations.append(
                    f"Line {node.lineno}: import from '{node.module}' is blocked."
                )
        elif isinstance(node, ast.Attribute):
            if node.attr in BANNED_DUNDERS:
                violations.append(
                    f"Line {node.lineno}: access to '{node.attr}' is blocked."
                )
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                if func.id in BANNED_BUILTINS:
                    violations.append(
                        f"Line {node.lineno}: builtin call '{func.id}()' is blocked."
                    )
            elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                mod_name = func.value.id
                attr = func.attr
                if mod_name == "os" and (
                    attr in BANNED_OS_CALLS
                    or attr.startswith("exec")
                    or attr.startswith("spawn")
                ):
                    violations.append(
                        f"Line {node.lineno}: 'os.{attr}()' is blocked."
                    )
                elif mod_name == "shutil" and attr in BANNED_SHUTIL_CALLS:
                    violations.append(
                        f"Line {node.lineno}: 'shutil.{attr}()' is blocked."
                    )

    return violations
