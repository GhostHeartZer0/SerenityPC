# exact_circuit_sandbox_guard.py
# Drop-in parser-boundary Ellipsis ('...') guard for exact_circuit_sandbox.
# Catches literal '...', Unicode '…', Python Ellipsis, and nested ast.Constant(Ellipsis)
# and returns a clean, self-correcting error so the model immediately retries in-turn.

import ast
from typing import Any, Optional


def format_ellipsis_error(n_vars: int) -> str:
    upper = max(0, int(n_vars) - 1)
    return (
        f"ERROR: Placeholder '...' detected. Pass an explicit Boolean expression "
        f"using variables x0..x{upper} and operators &, |, ^, ~."
    )


def validate_circuit_expression_boundary(expr: Any, n_vars: int = 4) -> Optional[str]:
    """
    Call this at the very start of exact_circuit_sandbox before parsing/evaluating `expr`.
    Returns an error string if a placeholder ellipsis is detected, or None if valid.
    """
    if expr is Ellipsis:
        return format_ellipsis_error(n_vars)

    if isinstance(expr, str):
        if "..." in expr or "…" in expr:
            return format_ellipsis_error(n_vars)
        try:
            tree = ast.parse(expr, mode="eval")
        except SyntaxError:
            # Let the downstream circuit parser report normal syntax errors.
            return None
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and node.value is Ellipsis:
                return format_ellipsis_error(n_vars)
    return None


if __name__ == "__main__":
    # Quick self-test
    assert validate_circuit_expression_boundary(..., 5) == (
        "ERROR: Placeholder '...' detected. Pass an explicit Boolean expression "
        "using variables x0..x4 and operators &, |, ^, ~."
    )
    assert validate_circuit_expression_boundary("x0 & ... & x3", 4) == (
        "ERROR: Placeholder '...' detected. Pass an explicit Boolean expression "
        "using variables x0..x3 and operators &, |, ^, ~."
    )
    assert validate_circuit_expression_boundary("x0 | …", 3) == (
        "ERROR: Placeholder '...' detected. Pass an explicit Boolean expression "
        "using variables x0..x2 and operators &, |, ^, ~."
    )
    assert validate_circuit_expression_boundary("(x0 & ~x1) ^ (x2 | x3)", 4) is None
    print("exact_circuit_sandbox_guard self-test PASSED.")