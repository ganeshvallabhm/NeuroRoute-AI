"""Safe AST-validated deterministic arithmetic calculator (zero eval/exec)."""

import ast
import math
import time
from typing import Any, Callable

from pydantic import BaseModel, Field

from app.components.base import BaseComponent, ComponentError

MAX_EXPRESSION_LENGTH = 300
MAX_AST_NODES = 64
MAX_AST_DEPTH = 12
MAX_EXPONENT_ABS = 1000.0
MAX_INT_POW_BITS = 4096
MAX_MAGNITUDE = 1e100

_ALLOWED_CONSTANTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
}


def _safe_pow(base: int | float, exp: int | float) -> int | float:
    if abs(exp) > MAX_EXPONENT_ABS:
        raise CalculatorValidationError(
            f"Exponent magnitude {abs(exp)} exceeds safe limit ({MAX_EXPONENT_ABS})."
        )
    if isinstance(base, int) and isinstance(exp, int) and exp > 0 and abs(base) > 1:
        estimated_bits = abs(base).bit_length() * exp
        if estimated_bits > MAX_INT_POW_BITS:
            raise CalculatorValidationError(
                "Integer exponentiation exceeds safe bit-width limit."
            )
    try:
        result = base**exp
    except OverflowError as exc:
        raise CalculatorValidationError("Exponentiation overflowed safe float range.") from exc
    except ZeroDivisionError as exc:
        raise CalculatorValidationError("Division by zero in exponentiation.") from exc

    if isinstance(result, complex) or (
        isinstance(result, float) and (math.isnan(result) or math.isinf(result))
    ):
        raise CalculatorValidationError("Operation resulted in non-real or infinite value.")
    if abs(result) > MAX_MAGNITUDE:
        raise CalculatorValidationError("Result magnitude exceeds safe numeric bounds.")
    return result


_ALLOWED_FUNCTIONS: dict[str, Callable[..., int | float]] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sqrt": math.sqrt,
    "pow": _safe_pow,
    "floor": math.floor,
    "ceil": math.ceil,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "log10": math.log10,
    "exp": math.exp,
}


class CalculatorValidationError(ValueError):
    """Raised when a mathematical expression violates safety or syntax rules."""


def _check_ast_limits(node: ast.AST) -> None:
    node_count = 0

    def walk(current: ast.AST, depth: int) -> None:
        nonlocal node_count
        node_count += 1
        if node_count > MAX_AST_NODES:
            raise CalculatorValidationError(
                f"Expression exceeds maximum AST node count ({MAX_AST_NODES})."
            )
        if depth > MAX_AST_DEPTH:
            raise CalculatorValidationError(
                f"Expression exceeds maximum nesting depth ({MAX_AST_DEPTH})."
            )
        for child in ast.iter_child_nodes(current):
            walk(child, depth + 1)

    walk(node, 1)


def _eval_node(node: ast.AST) -> int | float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)

    if isinstance(node, ast.Constant):
        if type(node.value) not in (int, float):
            raise CalculatorValidationError(
                f"Unsupported literal type: {type(node.value).__name__}."
            )
        if isinstance(node.value, float) and (math.isnan(node.value) or math.isinf(node.value)):
            raise CalculatorValidationError("Non-finite floating-point literal is not allowed.")
        return node.value

    if isinstance(node, ast.Name):
        if node.id not in _ALLOWED_CONSTANTS:
            raise CalculatorValidationError(f"Unknown or disallowed identifier: '{node.id}'.")
        return _ALLOWED_CONSTANTS[node.id]

    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand)
        if isinstance(node.op, ast.UAdd):
            return +operand
        if isinstance(node.op, ast.USub):
            return -operand
        raise CalculatorValidationError(f"Disallowed unary operator: {type(node.op).__name__}.")

    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        try:
            if isinstance(node.op, ast.Add):
                result = left + right
            elif isinstance(node.op, ast.Sub):
                result = left - right
            elif isinstance(node.op, ast.Mult):
                result = left * right
            elif isinstance(node.op, ast.Div):
                result = left / right
            elif isinstance(node.op, ast.FloorDiv):
                result = left // right
            elif isinstance(node.op, ast.Mod):
                result = left % right
            elif isinstance(node.op, ast.Pow):
                result = _safe_pow(left, right)
            else:
                raise CalculatorValidationError(
                    f"Disallowed binary operator: {type(node.op).__name__}."
                )
        except ZeroDivisionError as exc:
            raise CalculatorValidationError("Division or modulo by zero is not allowed.") from exc
        except OverflowError as exc:
            raise CalculatorValidationError("Arithmetic overflow.") from exc

        if isinstance(result, float) and (math.isnan(result) or math.isinf(result)):
            raise CalculatorValidationError("Arithmetic produced non-finite value.")
        if abs(result) > MAX_MAGNITUDE:
            raise CalculatorValidationError("Result magnitude exceeds safe numeric bounds.")
        return result

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise CalculatorValidationError(
                "Only direct allowlisted math function calls are permitted."
            )
        if node.keywords:
            raise CalculatorValidationError("Keyword arguments are not allowed in expressions.")
        fn_name = node.func.id
        if fn_name not in _ALLOWED_FUNCTIONS:
            raise CalculatorValidationError(f"Disallowed function call: '{fn_name}'.")
        args = [_eval_node(arg) for arg in node.args]
        if fn_name in {"min", "max"} and not args:
            raise CalculatorValidationError(f"Function '{fn_name}' requires at least one argument.")
        if fn_name == "pow" and len(args) != 2:
            raise CalculatorValidationError("Function 'pow' requires exactly two arguments.")
        try:
            result = _ALLOWED_FUNCTIONS[fn_name](*args)
        except (ValueError, TypeError, OverflowError, ZeroDivisionError) as exc:
            raise CalculatorValidationError(f"Math function error in '{fn_name}': {exc}") from exc
        if isinstance(result, float) and (math.isnan(result) or math.isinf(result)):
            raise CalculatorValidationError("Math function returned non-finite value.")
        if abs(result) > MAX_MAGNITUDE:
            raise CalculatorValidationError("Result magnitude exceeds safe numeric bounds.")
        return result

    raise CalculatorValidationError(f"Disallowed expression syntax: {type(node).__name__}.")


def evaluate_expression(expression: str) -> tuple[int | float, float]:
    """Validate and deterministically compute an arithmetic expression via AST allowlist."""
    start = time.monotonic()
    cleaned = expression.strip()
    if not cleaned:
        raise CalculatorValidationError("Expression cannot be empty.")
    if len(cleaned) > MAX_EXPRESSION_LENGTH:
        raise CalculatorValidationError(
            f"Expression length exceeds {MAX_EXPRESSION_LENGTH} characters."
        )

    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as exc:
        raise CalculatorValidationError(f"Malformed arithmetic expression: {exc.msg}.") from exc

    _check_ast_limits(tree)
    result = _eval_node(tree)
    elapsed_ms = round((time.monotonic() - start) * 1000.0, 4)
    return result, elapsed_ms


class CalculatorInput(BaseModel):
    """Input schema for safe deterministic arithmetic execution."""

    expression: str = Field(min_length=1, max_length=MAX_EXPRESSION_LENGTH)


class CalculatorOutput(BaseModel):
    """Output schema for safe deterministic arithmetic execution."""

    expression: str
    result: int | float
    formatted_result: str
    evaluated_without_llm: bool = True
    duration_ms: float


class CalculatorComponent(BaseComponent):
    """Allowlisted AST-validated deterministic calculator component."""

    component_id = "tool.calculator"
    category = "deterministic_tool"
    name = "Safe Deterministic Calculator"
    description = (
        "AST-validated arithmetic and safe math evaluator executing deterministically "
        "without an LLM; rejects code execution, attribute access, and unbounded powers."
    )
    capabilities = ["arithmetic", "deterministic_math", "no_llm"]
    input_model = CalculatorInput
    output_model = CalculatorOutput
    uses_llm = False

    def __init__(self, *, timeout_seconds: float = 2.0) -> None:
        super().__init__(timeout_seconds=timeout_seconds)

    async def _run(self, parsed_input: BaseModel) -> tuple[BaseModel, dict[str, Any]]:
        assert isinstance(parsed_input, CalculatorInput)
        try:
            value, duration_ms = evaluate_expression(parsed_input.expression)
        except CalculatorValidationError as exc:
            raise ComponentError(
                str(exc),
                status="rejected",
                error_category="unsafe_or_invalid_expression",
            ) from exc

        formatted = (
            str(int(value))
            if isinstance(value, float) and value.is_integer()
            else str(value)
        )
        output = CalculatorOutput(
            expression=parsed_input.expression.strip(),
            result=value,
            formatted_result=formatted,
            evaluated_without_llm=True,
            duration_ms=duration_ms,
        )
        return output, {"is_model_call": False}
