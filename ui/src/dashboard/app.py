import panel as pn
import xarray as xr

from dashboard.compute import ComputeService
from dashboard.pages import Page
from dashboard.sidebar import Sidebar
from dashboard.utils.dask import PanelProgress
from dashboard.utils.state import AppState
from zarr_project.cli import export

pn.extension(sizing_mode="stretch_width", throttled=True)

state = AppState()
bar = pn.indicators.Progress(value=0, max=100)
status = pn.pane.Markdown("")
compute = ComputeService(progress_factory=lambda: PanelProgress(bar, status))

pages = sorted((P(state, compute) for P in Page.registry.values()), key=lambda p: p.order)
menu = pn.ui.TabMenu(items=[{"label": p.title} for p in pages], active=0, color="light", sizing_mode="fixed")

main = pn.bind(lambda i: pages[i].tab_widget, menu.param.active)

run_button = pn.ui.SplitButton(label="Run view", items=[{"label": "Run page"}])

async def on_run(value):
    if state.path is None:
        return

    scope = value if isinstance(value, str) else value["label"]
    page: Page = pages[menu.active]

    if len(page.tabs) < 1:
        return

    reqs = page.active_tab.requests() if scope == "Run view" else page.requests()

    try:
        await compute.run(state.path, reqs)
    except Exception as e:
        status.object = f"**Failed**: {e}"

run_button.on_click(on_run)
compute.param.watch(lambda e: setattr(run_button, "disabled", e.new), "busy")

pn.ui.Page(
    title="Zarr coverage explorer",
    sidebar=[Sidebar(state=state), bar, status],
    header=[pn.Row(pn.layout.HSpacer(), menu, run_button)],
    main=[main],
).servable()
