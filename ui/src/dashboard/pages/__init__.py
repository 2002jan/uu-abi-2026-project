import importlib
import pkgutil
from typing import Callable, ClassVar

import panel as pn
import param
from panel.viewable import Viewable

from dashboard.utils.state import AppState
from zarr_project.stats.request import Request
from zarr_project.stats.results import Results


class Tab(pn.viewable.Viewer):
    title: ClassVar[str] = ""
    order: ClassVar[int] = 0
    state = param.ClassSelector(class_=AppState)
    compute = param.Parameter(doc="ComputeService shared by all tabs")
    page = param.Parameter(doc="The Page that this tab belongs to")

    def requests(self) -> list[Request]:
        return []

    def view(self, res: Results):
        raise NotImplementedError

    def options(self) -> list[str]:
        return [p for p in self.param if p not in Tab.param]

    def stale(self) -> bool:
        return False

    def _render(self, *_, view=None):
        path = self.state.path
        if path is None:
            return pn.pane.Markdown("No dataset selected")

        if self.stale():
            return pn.pane.Markdown("Loading...")

        try:
            reqs = self.requests()
            res = self.compute.available(path, reqs)

            if res is None:
                names = ", ".join(sorted({r.calc.name for r in self.compute.missing(path, reqs)}))
                return pn.ui.Alert(object=f"**Needs run:** {names}. Press **Run** to compute.", severity="info")

            return (view or self.view)(res)
        except Exception as e:
            return pn.ui.Alert(object=f"**{type(e).__name__}:** {e}", severity="danger")

    def _filter_deps(self):
        return [*(self.state.param[f] for f in AppState.FILTERS), *(self.page.param[p] for p in self.page.filters())]

    def bound(self, fn, *options):
        deps = [*self._filter_deps(), self.compute.param.version, *(self.param[o] for o in options)]
        return pn.panel(pn.bind(lambda *_: self._render(view=fn), *deps), loading_indicator=True)

    def options_panel(self):
        opts = self.options()
        return pn.Param(self.param, parameters=opts, show_name=False, default_layout=pn.Row) if opts else None

    def __panel__(self):
        deps = [*self._filter_deps(), self.compute.param.version, *(self.param[p] for p in self.options())]
        return pn.Column(
            self.options_panel(),
            pn.panel(pn.bind(self._render, *deps), loading_indicator=True)
        )

class Page(pn.viewable.Viewer):
    title: ClassVar[str] = ""
    order: ClassVar[int] = 0
    registry: ClassVar[dict[str, type[Page]]] = {}
    _tab_classes: ClassVar[list[type[Tab]]] = []

    state = param.ClassSelector(class_=AppState)
    compute = param.Parameter()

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


    def __init__(self, **params):
        super().__init__(**params)
        self.tabs: list[Tab] = sorted((cls(state=self.state, compute=self.compute, page=self) for cls in self._tab_classes), key=lambda t: t.order)
        self.tab_widget = pn.ui.Tabs(*((t.title, t) for t in self.tabs), dynamic=True, sizing_mode="stretch_width")

    def filters(self) -> list[str]:
        return [p for p in self.param if p not in Page.param]

    @property
    def active_tab(self) -> Tab:
        return self.tabs[self.tab_widget.active]

    def requests(self) -> list[Request]:
        return [r for t in self.tabs for r in t.requests()]

    def header(self):
        return None

    def __panel__(self) -> Viewable:
        f = self.filters()
        bar = pn.Param(self.param, parameters=f, show_name=False, default_layout=pn.Row) if f else None
        return pn.Column(*(x for x in (bar, self.header(), self.tab_widget) if x is not None))

pkg = importlib.import_module(__package__)
for info in pkgutil.walk_packages(pkg.__path__, prefix=pkg.__name__ + "."):
    importlib.import_module(info.name)