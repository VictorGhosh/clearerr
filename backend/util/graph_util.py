from datetime import datetime, timedelta
from matplotlib.dates import DateFormatter, DayLocator
from matplotlib.figure import Figure

BACKGROUND = "#2a2a2a" # same as the panels on the page
GRID = "#3a3a3a"
TEXT = "#cccccc"

def draw_graph(path: str, title: str, lines: list, days: int, stacked: bool) -> None:
    '''Save a graph as a png. Each line has a label, a color and its values in bytes by timestamp'''
    fig = Figure(figsize=(5, 3), dpi=200, facecolor=BACKGROUND, layout="constrained")
    ax = fig.subplots()
    ax.set_facecolor(BACKGROUND)

    bottom = {}
    for label, color, values in lines:
        times = [datetime.fromtimestamp(t) for t in values]
        sizes = [v / 1024 ** 4 for v in values.values()]
        if stacked:
            base = [bottom.get(t, 0) for t in values]
            sizes = [s + b for s, b in zip(sizes, base)]
            ax.fill_between(times, base, sizes, color=color, alpha=0.3, linewidth=0)
            bottom = dict(zip(values, sizes))
        ax.plot(times, sizes, color=color, linewidth=1.3, label=label, linestyle="--" if label == "Target" else "-")
    if stacked:
        ax.set_ylim(bottom=0)
    # always the full time, even if prometheus does not go back that far yet
    ax.set_xlim(datetime.now() - timedelta(days=days), datetime.now())

    ax.set_title(title, loc="left", color=TEXT, fontsize=10)
    ax.tick_params(colors=TEXT, labelsize=8, length=0)
    ax.xaxis.set_major_locator(DayLocator(interval=days // 6))
    ax.xaxis.set_major_formatter(DateFormatter("%m/%d"))
    ax.yaxis.set_major_formatter(lambda value, _: f"{value:g} TB")
    ax.grid(color=GRID, linewidth=0.5)
    ax.spines[:].set_visible(False)
    fig.legend(loc="outside lower left", ncols=len(lines), frameon=False, labelcolor=TEXT, fontsize=8)

    fig.savefig(path, format="png")
