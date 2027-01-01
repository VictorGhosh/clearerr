from datetime import datetime
from matplotlib.dates import AutoDateLocator, DateFormatter, DayLocator
from matplotlib.figure import Figure

BACKGROUND = "#2a2a2a" # same as the panels on the page
GRID = "#3a3a3a"
TEXT = "#cccccc"

def draw_graph(path: str, title: str, lines: list, stacked: bool) -> None:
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

    # start at the first value, prometheus may not go back far yet
    start = datetime.fromtimestamp(min(min(values) for _, _, values in lines))
    days = (datetime.now() - start).days
    ax.set_xlim(start, datetime.now())
    if days < 1:
        ax.xaxis.set_major_locator(AutoDateLocator())
        ax.xaxis.set_major_formatter(DateFormatter("%H:%M"))
    else:
        ax.xaxis.set_major_locator(DayLocator(interval=max(days // 6, 1)))
        ax.xaxis.set_major_formatter(DateFormatter("%m/%d"))

    ax.set_title(title, loc="left", color=TEXT, fontsize=10)
    ax.tick_params(colors=TEXT, labelsize=8, length=0)
    ax.yaxis.set_major_formatter(lambda value, _: f"{value:g} TB")
    ax.grid(color=GRID, linewidth=0.5)
    ax.spines[:].set_visible(False)
    fig.legend(loc="outside lower left", ncols=len(lines), frameon=False, labelcolor=TEXT, fontsize=8)

    fig.savefig(path, format="png")
