import importlib
import pkgutil
from typing import Callable, ClassVar

import panel as pn
import param
import xarray as xr

from dashboard.compute import ComputeService
from dashboard.utils.state import AppState
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class Tab(pn.viewable.Viewer):
    title: ClassVar[str] = ""
    order: ClassVar[int] = 0
    state = param.ClassSelector(class_=AppState)
    compute = param.Parameter(doc="ComputeService shared by all tabs")

    def requests(self) -> list[Request]:
        return []

    def view(self, res: Results):
        raise NotImplementedError

    def options(self) -> list[str]:
        return [p for p in self.param if p not in Tab.param]

    def _render(self, *_, view=None):
        path = self.state.path
        if path is None:
            return pn.pane.Markdown("No dataset selected")

        reqs = self.requests()
        res = self.compute.available(path, reqs)

        if res is None:
            names = ", ".join(sorted({r.calc.name for r in self.compute.missing(path, reqs)}))
            return pn.pane.Alert(f"**Needs run:** {names}. Press **Run** to compute.", alert_type="info")

        return (view or self.view)(res)

    def bound(self, fn, *options):
        deps = [self.state.param.path, self.compute.param.version, *(self.param[o] for o in options)]
        return pn.panel(pn.bind(lambda *_: self._render(view=fn), *deps), loading_indicator=True)

    def __panel__(self):
        deps = [self.state.param.path, self.compute.param.version, *(self.param[p] for p in self.options())]
        return pn.panel(pn.bind(self._render, *deps), loading_indicator=True)

class Page:
    title: ClassVar[str] = ""
    order: ClassVar[int] = 0
    registry: ClassVar[dict[str, type[Page]]] = {}
    _tab_classes: ClassVar[list[type[Tab]]] = []

    def __init_subclass__(cls, **kwargs) -> None:
        super().__init_subclass__(**kwargs)
        cls._tab_classes = []
        Page.registry[cls.__name__] = cls

    @classmethod
    def tab(cls, _tab_cls: type[Tab] | None = None, *, title: str | None = None) -> Callable:
        if cls is Page:
            raise TypeError("Cannot register tab to abstract Page")

        def decorator(tab_cls: type[Tab]) -> type[Tab]:
            if not issubclass(tab_cls, Tab):
                raise TypeError(f"{tab_cls.__name__} must be a subclass of Tab")

            tab_cls.title = title or tab_cls.title or tab_cls.__name__

            if tab_cls not in cls._tab_classes:
                cls._tab_classes.append(tab_cls)
            return tab_cls

        return decorator(_tab_cls) if _tab_cls is not None else decorator


    def __init__(self, state: AppState, compute: ComputeService):
        self.tabs: list[Tab] = sorted((cls(state=state, compute=compute) for cls in self._tab_classes), key=lambda t: t.order)
        self.tab_widget = pn.ui.Tabs(*((t.title, t) for t in self.tabs), dynamic=True, sizing_mode="stretch_width")

    @property
    def active_tab(self) -> Tab:
        return self.tabs[self.tab_widget.active]

    def requests(self) -> list[Request]:
        return [r for t in self.tabs for r in t.requests()]

pkg = importlib.import_module(__package__)
for info in pkgutil.walk_packages(pkg.__path__, prefix=pkg.__name__ + "."):
    importlib.import_module(info.name)