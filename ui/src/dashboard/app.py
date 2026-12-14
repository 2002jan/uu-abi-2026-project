import panel as pn

from dashboard.compute import ComputeService
from dashboard.pages import Page
from dashboard.sidebar import Sidebar
from dashboard.utils.dask import PanelProgress
from dashboard.utils.state import AppState

pn.extension(sizing_mode="stretch_width", throttled=True)

state = AppState()
bar = pn.ui.LinearProgress(value=0, max=100, visible=False)
status = pn.pane.Markdown("")
compute = ComputeService(progress_factory=lambda: PanelProgress(bar, status))

pages = sorted((P(state=state, compute=compute) for P in Page.registry.values()), key=lambda p: p.order)
menu = pn.ui.TabMenu(
    items=[{"label": p.title} for p in pages],
    active=0,
    color="light",
    sizing_mode="fixed",
    sx={
        "& .MuiTab-root": {"color": "rgba(255, 255, 255, 0.75)"},
        "& .MuiTab-root.Mui-selected": {"color": "#fff"},
        "& .MuiTabs-indicator": {"backgroundColor": "#fff"},
    },
)

main = pn.bind(lambda i: pages[i], menu.param.active)

def _show(i):
    for j, p in enumerate(pages):
        p.visible = j == i

menu.param.watch(lambda e: _show(e.new), "active")
_show(menu.active)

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

def _busy(e):
    run_button.disabled = e.new
    bar.visible = e.new

compute.param.watch(_busy, "busy")

pn.ui.Page(
    title="Zarr coverage explorer",
    sidebar=[Sidebar(state=state), bar, status],
    header=[pn.Row(pn.layout.HSpacer(), menu, run_button)],
    main=[main],
).servable()
