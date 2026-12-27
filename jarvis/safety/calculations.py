"""Whether a Python script does nothing but calculate. Such a script may run without a question.

Everything that isn't known to be harmless counts as something else: this only has to know what a calculation needs.
"""

from __future__ import annotations

import ast
import builtins
import importlib
from functools import cache
from types import ModuleType

LONGEST_SCRIPT = 20_000
MODULES = {
    "bisect", "calendar", "cmath", "collections", "datetime", "decimal", "fractions", "functools", "heapq", "itertools", "json",
    "math", "operator", "random", "re", "statistics", "string", "textwrap", "unicodedata",
}  # fmt: skip
# Built-in functions that only work out something
FUNCTIONS = {
    "abs", "all", "any", "ascii", "bin", "bool", "bytes", "chr", "complex", "dict", "divmod", "enumerate", "filter", "float",
    "format", "frozenset", "hash", "hex", "int", "isinstance", "iter", "len", "list", "map", "max", "min", "next", "oct", "ord",
    "pow", "print", "range", "repr", "reversed", "round", "set", "slice", "sorted", "str", "sum", "tuple", "type", "zip",
    "ArithmeticError", "Exception", "IndexError", "KeyError", "OverflowError", "StopIteration", "TypeError", "ValueError",
    "ZeroDivisionError", "NotImplemented", "Ellipsis",
}  # fmt: skip
OTHER_FUNCTIONS = set(dir(builtins)) - FUNCTIONS
# From these, a program gets at everything else that is in memory.
INNER_PARTS = ("_", "gi_", "cr_", "ag_", "f_", "tb_", "co_", "func_")
# They get at such a part by a name that stands in a text.
BY_NAME = {"attrgetter", "methodcaller", "Formatter", "update_wrapper", "wraps"}


def only_calculates(script: str) -> bool:
    if len(script) > LONGEST_SCRIPT or "__" in script:
        return False
    try:
        tree = ast.parse(script)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    nodes = list(ast.walk(tree))
    modules: dict[str, str] = {}
    own = {node.arg for node in nodes if isinstance(node, ast.arg)}
    for node in nodes:
        match node:
            case ast.Import():
                for name in node.names:
                    if name.name not in MODULES:
                        return False
                    modules[name.asname or name.name] = name.name
            case ast.ImportFrom():
                if node.level or node.module not in MODULES:
                    return False
                for name in node.names:
                    if name.name not in _harmless_names(node.module):
                        return False
                    own.add(name.asname or name.name)
            case ast.Name(ctx=ast.Store()):
                own.add(node.id)
            case ast.FunctionDef() | ast.ClassDef():
                own.add(node.name)
            case ast.ExceptHandler() if node.name:
                own.add(node.name)
            case ast.AsyncFunctionDef() | ast.Await() | ast.AsyncFor() | ast.AsyncWith() | ast.With() | ast.Match():
                return False
    if not own.isdisjoint(modules) or not own.isdisjoint(OTHER_FUNCTIONS):
        # Outside the place where it gets its new meaning, such a name still has the old one.
        return False
    fine = FUNCTIONS | own
    for node in nodes:
        match node:
            case ast.Name(ctx=ast.Load()) if node.id not in fine and node.id not in modules:
                return False
            case ast.Attribute(value=ast.Name(id=name)) if name in modules:
                if node.attr not in _harmless_names(modules[name]) or not isinstance(node.ctx, ast.Load):
                    return False
            case ast.Attribute() if node.attr.startswith(INNER_PARTS):
                return False
    # A module that is handed on would be out of sight.
    used = {id(node.value) for node in nodes if isinstance(node, ast.Attribute)}
    return all(id(node) in used for node in nodes if isinstance(node, ast.Name) and node.id in modules)


@cache
def _harmless_names(module: str) -> frozenset[str]:
    """What a module offers, without the other modules that it uses itself."""
    there = importlib.import_module(module)
    names = getattr(there, "__all__", None) or [name for name in dir(there) if not name.startswith("_")]
    return frozenset(name for name in names if not isinstance(getattr(there, name, None), ModuleType)) - BY_NAME
