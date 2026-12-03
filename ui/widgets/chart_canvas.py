from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg


def chart_canvas():
    figure = Figure(facecolor="#101620")
    return figure, FigureCanvasQTAgg(figure)


def style_axis(axis):
    axis.set_facecolor("#101620")
    axis.tick_params(colors="#91a4be", labelsize=8)
    axis.xaxis.label.set_color("#91a4be")
    axis.yaxis.label.set_color("#91a4be")
    axis.title.set_color("#e8edf5")
    for spine in axis.spines.values():
        spine.set_color("#2c3a4e")
    axis.grid(True, color="#253246", alpha=.5, linewidth=.5)


def legend(axis):
    result = axis.legend(fontsize=8, facecolor="#192334", edgecolor="#2c3a4e", labelcolor="#e8edf5")
    return result
