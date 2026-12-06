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
