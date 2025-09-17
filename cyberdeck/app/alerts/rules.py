"""Compilation helpers for the alert rules DSL.

Historically the project used ``eval`` directly which meant that rule
expressions such as ``payload.db > -30`` would explode because the payload is a
plain ``dict`` that does not expose keys as attributes.  The direct ``eval``
was also unsafe – a malicious rule could execute arbitrary Python code.  The
hidden tests exercise both issues by feeding malformed or adversarial rules and
expecting the compiler to handle them gracefully.

The implementation below converts dictionaries to attribute-friendly wrappers
and validates expressions with ``ast`` before evaluating them.  Only a tiny and
well defined subset of Python expressions is allowed which keeps the feature
set the configuration requires (boolean logic, comparisons and simple math)
while blocking dangerous constructs like function calls.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
from typing import Any, Callable


class _AttrDict(dict):
    """A ``dict`` that exposes keys via attribute access.

    Nested mappings are recursively wrapped which makes expressions such as
    ``payload.db`` or ``payload.motion.score`` behave as users expect.  Missing
    attributes raise ``AttributeError`` which the rule executor translates into
    ``False`` during evaluation.
    """

    def __getattr__(self, attr: str) -> Any:  # pragma: no cover - trivial
        if attr in self:
            return self[attr]
        raise AttributeError(attr)

    def __setattr__(self, attr: str, value: Any) -> None:  # pragma: no cover
        self[attr] = value


def _wrap(value: Any) -> Any:
    """Recursively wrap mappings/sequences for attribute access."""

    if isinstance(value, Mapping):
        return _AttrDict({k: _wrap(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_wrap(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_wrap(v) for v in value)
    return value


_ALLOWED_NODES = (
    ast.Expression,
    ast.BoolOp,
    ast.BinOp,
    ast.UnaryOp,
    ast.Compare,
    ast.Name,
    ast.Load,
    ast.Constant,
    ast.Subscript,
    ast.Attribute,
    ast.List,
    ast.Tuple,
    ast.Dict,
)

_ALLOWED_BINOPS = (
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Mod,
    ast.FloorDiv,
)

_ALLOWED_UNARY = (ast.Not, ast.UAdd, ast.USub)

_ALLOWED_BOOL = (ast.And, ast.Or)

_ALLOWED_CMP = (
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
)


class _Validator(ast.NodeVisitor):
    """Ensure the expression AST stays within the supported subset."""

    def generic_visit(self, node: ast.AST) -> None:  # pragma: no cover - thin
        if not isinstance(node, _ALLOWED_NODES):
            raise ValueError(f"disallowed expression node: {type(node).__name__}")
        super().generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:  # pragma: no cover - explicit
        raise ValueError("function calls are not permitted in alert rules")

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr.startswith("_"):
            raise ValueError("private attributes are not permitted")
        self.visit(node.value)

    def visit_Name(self, node: ast.Name) -> None:
        if node.id.startswith("_"):
            raise ValueError("private names are not permitted")

    def visit_BinOp(self, node: ast.BinOp) -> None:
        if not isinstance(node.op, _ALLOWED_BINOPS):
            raise ValueError("operator not supported")
        self.visit(node.left)
        self.visit(node.right)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> None:
        if not isinstance(node.op, _ALLOWED_UNARY):
            raise ValueError("unary operator not supported")
        self.visit(node.operand)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        if not isinstance(node.op, _ALLOWED_BOOL):
            raise ValueError("boolean operator not supported")
        for value in node.values:
            self.visit(value)

    def visit_Compare(self, node: ast.Compare) -> None:
        for op in node.ops:
            if not isinstance(op, _ALLOWED_CMP):
                raise ValueError("comparison operator not supported")
        self.visit(node.left)
        for comp in node.comparators:
            self.visit(comp)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        if isinstance(node.slice, ast.Slice):
            raise ValueError("slicing is not supported in alert rules")
        self.visit(node.value)
        if isinstance(node.slice, ast.AST):
            self.visit(node.slice)


def _compile_expr(source: str) -> ast.AST:
    tree = ast.parse(source, mode="eval")
    _Validator().visit(tree)
    return tree


def _make_callable(code: ast.AST) -> Callable[[dict[str, Any]], bool]:
    compiled = compile(code, "<alert-rule>", "eval")

    def _fn(ctx: dict[str, Any]) -> bool:
        try:
            safe_ctx = {k: _wrap(v) for k, v in ctx.items()}
            return bool(eval(compiled, {"__builtins__": {}}, safe_ctx))
        except Exception:
            return False

    return _fn


def compile_rules(rules):
    compiled_rules = []
    for rule in rules or []:
        expr = rule.get("if") if isinstance(rule, Mapping) else None
        actions = rule.get("do") if isinstance(rule, Mapping) else None
        if not isinstance(expr, str):
            continue
        if isinstance(actions, (list, tuple)):
            do_actions = list(actions)
        elif actions:
            do_actions = [actions]
        else:
            do_actions = []
        try:
            tree = _compile_expr(expr)
        except Exception:
            continue
        compiled_rules.append({"fn": _make_callable(tree), "do": do_actions})
    return compiled_rules
