import inspect
from dataclasses import dataclass, is_dataclass
from typing import TYPE_CHECKING, Any, Callable, Literal, get_type_hints

if TYPE_CHECKING:
    from zarr_project.stats.request import Request

@dataclass(frozen=True)
class Calculation:
    name: str
    kind: Literal["metric", "derived"]
    func: Callable
    params: type
    version: int = 1
    cache: bool = True # Metrics only
    auto: bool | Callable[[Any], bool] = False # Cheap -> computed without pressing run
    requires: Callable[[Any], dict[str, "Request"]] | None = None # Derived only
    doc: str = ""

    def is_auto(self, params) -> bool:
        return self.auto(params) if callable(self.auto) else bool(self.auto)

CALCULATIONS: dict[str, Calculation] = {}

def _register(calculation: Calculation):
    if calculation.name in CALCULATIONS:
        raise ValueError(f"metric {calculation.name!r} registered twice")

    CALCULATIONS[calculation.name] = calculation

def _params_type(func: Callable) -> type:
    sig = inspect.signature(func)
    f_params = list(sig.parameters.values())

    if len(f_params) < 2:
        raise TypeError(
            f"`{func.__name__}` must take at least 2 parameters"
        )

    params_type: type | None = None
    type_hints = get_type_hints(func)

    for p in f_params:
        if p.name == "params":
            params_type = type_hints.get(p.name)

    if params_type is None:
        raise TypeError(
            f"The params parameter in `{func.__name__}` must have a type annotation."
        )

    if not is_dataclass(params_type) or not params_type.__dataclass_params__.frozen:
        raise TypeError(
            f"The `{params_type}` must be a frozen dataclass."
        )

    return params_type

def metric(*, version = 1, cache=True, auto=False, name=None):
    def decorator(func):
        _register(Calculation(
            name or func.__name__,
            "metric",
            func,
            _params_type(func),
            version,
            cache,
            auto,
            doc=inspect.getdoc(func) or ""
        ))

        return func
    return decorator

def derived(*, requires, version=1, name=None):
    """requires(params) -> {argument name: Request}"""
    def decorator(func):
        _register(Calculation(
            name or func.__name__,
            "derived",
            func,
            _params_type(func),
            version,
            cache=False,
            auto=True,
            requires=requires,
            doc=inspect.getdoc(func) or ""
        ))

        return func
    return decorator