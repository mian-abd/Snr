"""Comparison, robustness, and priority-sweep plots for the held-out evaluations (Nov 5, Nov 26).

    uv run --project backend python -m app.learned.plots
    uv run --project backend python -m app.learned.plots --slides OUT_DIR   # dark, for a deck

Reads the committed reports and writes PNG and SVG figures to ``docs/figures``. Each plot has one
axis pair (no dual axes).

- ``cp3-heldout-accuracy-{cost,latency}``: accuracy against total cost and against median
  latency on the Checkpoint 3 test split, as small multiples for all prompts and for each task
  group. Every point is labeled directly; the report's tables hold the exact values.
- ``final-robustness`` and ``final-robustness-cost``: one row per robustness scenario on the
  fresh prompts and one panel per priority, as dumbbells joining the router told about the
  change and the same router keeping its old estimates; the always-strongest baseline is a faint
  reference tick and the change that really happened sits on a shaded band. Right answers, then
  billed cost on a log scale with free ($0) at the left.
- ``final-priority-sweep``: accuracy against billed cost as the cost weight rises, and against
  median time as the latency weight rises, each point labeled with its weight where it fits.
- ``scoring-fix-robustness``: the four scenarios the scoring fix targets, as dumbbells for the
  frozen and the fixed scoring, told and with old estimates: right answers, then median time or
  billed cost.
- ``final-model-landscape``: right answers against billed cost on the fresh prompts for every
  model of the wide study (the frozen pool and the added models, told apart by marker), with the
  frozen router's best-quality, lowest-cost and fastest settings on top.
- ``final-routing-mix``: how many fresh prompts each setting sends to each model, as a grid
  shaded on one blue ramp, with the count in every cell that is not zero.
- ``final-routing-errors``: the router's wrong answers at each priority split into unavoidable,
  under-routed and other avoidable, next to what over-routing cost (its own axis).
- ``provider-changes-timeline``: the five provider changes found during the project, against
  the checkpoints, the router freeze and the fresh-prompt runs.

Series use categorical slots 1 and 2 of a colorblind-validated palette; where two share a
panel they also differ in marker shape and have a legend. The routing-error split adds slot 3
next to a neutral gray, and the routing mix uses one sequential blue ramp. ``--slides`` writes
the all-prompts comparison panel alone and the other figures without their headings, in the
same slots' dark steps and larger type.
"""

from __future__ import annotations

import argparse
import math
import re
import textwrap
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, Literal

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.artist import Artist  # noqa: E402
from matplotlib.axes import Axes  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, Normalize, to_hex, to_rgb  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402
from matplotlib.path import Path as MarkerPath  # noqa: E402
from matplotlib.text import Text  # noqa: E402
from matplotlib.ticker import (  # noqa: E402
    FixedLocator,
    FuncFormatter,
    MaxNLocator,
    MultipleLocator,
    NullLocator,
)
from matplotlib.transforms import Bbox  # noqa: E402

from app.config import REPOSITORY_ROOT  # noqa: E402
from app.domain.models import (  # noqa: E402
    EvaluationSet,
    FinalEvaluationReport,
    LearnedRouterReport,
    LearnedStrategyOutcome,
    PrioritySweepPoint,
    RobustnessReport,
    ScenarioStrategy,
)
from app.domain.scoring_fix import ScoringFixEvaluation, ScoringFixReport  # noqa: E402
from app.domain.study import PoolStudyReport  # noqa: E402

REPORT_PATH = REPOSITORY_ROOT / "data" / "learned" / "cp3-full-router-comparison.json"
FINAL_REPORT_PATH = REPOSITORY_ROOT / "data" / "learned" / "final-evaluation.json"
SCORING_FIX_PATH = REPOSITORY_ROOT / "data" / "learned" / "scoring-fix-study.json"
WIDE_STUDY_PATH = REPOSITORY_ROOT / "data" / "learned" / "wide-study.json"
FIGURE_DIR = REPOSITORY_ROOT / "docs" / "figures"


@dataclass(frozen=True)
class Theme:
    surface: str
    ink: str
    ink_secondary: str
    muted: str
    grid: str
    axis: str
    learned: str
    baseline: str
    scale: float = 1.0  # type, marker, and label-offset scale
    band: str = "#f0efec"  # a neutral one step off the surface, behind a highlighted row
    third: str = "#00b894"  # categorical slot 3 (aqua)
    # One sequential blue for magnitude, low to high: steps 300 to 700 of the reference ramp.
    # On a dark surface the anchor flips (600 to 100), so small values sit near the surface in
    # both. Each validated as an ordinal ramp: monotone, steps apart, light end >= 2:1.
    ramp: tuple[str, ...] = ("#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e")


# Light-mode chart tokens from the dataviz reference palette (validated, slots 1 and 2).
LIGHT = Theme("#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7",
              "#2a78d6", "#eb6834")
# The same slots' dark steps (validated on dark surfaces), on the deck's card color.
SLIDE = Theme("#111316", "#f0efec", "#c3c2b7", "#898781", "#2c2c2a", "#383835",
              "#3987e5", "#d95926", scale=1.75, band="#1f2125", third="#00a888",
              ramp=("#1757ac", "#2370cd", "#338ced", "#6aabf1", "#9dc8f7", "#cce3fd"))
# Text inside a filled mark: the same two inks in both themes, chosen by the fill (_inside_ink).
INSIDE_DARK = "#0b0b0b"
INSIDE_LIGHT = "#ffffff"
LABELS = {
    "fixed_cheapest": "Always cheapest",
    "fixed_strongest": "Always strongest",
    "rule_balanced": "Rule-based router",
    "learned:quality": "Learned · quality",
    "learned:cost": "Learned · cost",
    "learned:latency": "Learned · faster",
    "learned:balanced": "Learned · balanced",
}
PANELS = [
    (None, "All prompts"),
    ("math", "GSM8K (math)"),
    ("qa", "MMLU-Pro (QA)"),
    ("code", "HumanEval+ and MBPP+ (code)"),
]
# Label offsets in points, tried in order; the first clear one wins, else the least overlap.
OFFSETS = [(9, 5, "left"), (9, -13, "left"), (-9, 5, "right"), (-9, -13, "right"),
           (0, 11, "center"), (0, -19, "center"), (9, 16, "left"), (9, -24, "left"),
           (-9, 16, "right"), (-9, -24, "right")]


@dataclass(frozen=True)
class Point:
    label: str
    learned: bool
    accuracy: float
    cost: float
    latency_s: float


def _points(strategies: list[LearnedStrategyOutcome], task: str | None) -> list[Point]:
    """One marker per series at each spot; strategies at the same spot share one label."""
    merged: dict[tuple[float, float, float], list[str]] = {}
    for strategy in strategies:
        if strategy.strategy_id not in LABELS:
            continue
        outcome = strategy if task is None else strategy.by_task[task]
        key = (
            round(outcome.accuracy * 100, 3),
            round(outcome.total_cost_usd, 6),
            round((outcome.median_latency_ms or 0.0) / 1000, 2),
        )
        merged.setdefault(key, []).append(strategy.strategy_id)
    points = []
    for key, ids in merged.items():
        baselines = [LABELS[item] for item in ids if not item.startswith("learned:")]
        learned = [LABELS[item].split(" · ")[1] for item in ids if item.startswith("learned:")]
        label = " = ".join(baselines + (["Learned · " + ", ".join(learned)] if learned else []))
        for is_learned in sorted({item.startswith("learned:") for item in ids}):
            # Only the last marker at a spot carries the label, so it is drawn once.
            points.append(Point("", is_learned, key[0], key[1], key[2]))
        points[-1] = Point(label, points[-1].learned, key[0], key[1], key[2])
    return points


def _place_labels(
    ax: Axes,
    points: list[Point],
    x_of: Callable[[Point], float],
    theme: Theme,
    skip_crowded: bool = False,
    obstacles: list[Bbox] | None = None,
    emphasis: Callable[[Point], bool] | None = None,
) -> None:
    """Label each point at the first clear offset. With ``skip_crowded``, a label that has no
    clear spot is left out instead of placed where it overlaps least. ``obstacles`` are more
    display-space boxes to keep labels off (unlabeled markers, a line). Points for which
    ``emphasis`` is true get their label in the primary ink, semibold."""
    figure = ax.figure
    renderer = figure.canvas.get_renderer()  # type: ignore[attr-defined]
    frame = ax.get_window_extent(renderer)
    taken: list[Bbox] = []
    centers = [tuple(ax.transData.transform((x_of(point), point.accuracy))) for point in points]
    reach = 7 * theme.scale
    for x, y in centers:
        taken.append(Bbox.from_extents(x - reach, y - reach, x + reach, y + reach))
    taken.extend(obstacles or [])

    def overlap(box: Bbox, own: tuple[float, float]) -> float:
        inside = frame.contains(box.x0, box.y0) and frame.contains(box.x1, box.y1)
        shared = 0.0
        for other in taken:
            both = Bbox.intersection(box, other)
            shared += both.width * both.height if both is not None else 0.0
        # No other point may sit closer to the label than the label's own point.
        def distance(center: tuple[float, ...]) -> float:
            dx = max(box.x0 - center[0], 0.0, center[0] - box.x1)
            dy = max(box.y0 - center[1], 0.0, center[1] - box.y1)
            return float(dx * dx + dy * dy)

        mine = distance(own)
        misleading = any(distance(center) < mine for center in centers if center != own)
        return shared + (0.0 if inside else 1e9) + (5e4 if misleading else 0.0)

    for point in sorted(points, key=lambda item: -item.accuracy):
        if not point.label:
            continue
        strong = emphasis is not None and emphasis(point)
        ink = theme.ink if strong else theme.ink_secondary
        weight: dict[str, Any] = {"fontweight": "semibold"} if strong else {}
        best: tuple[float, Bbox, tuple[float, float, str]] | None = None
        for base_dx, base_dy, align in OFFSETS:
            offset = (base_dx * theme.scale, base_dy * theme.scale, align)
            dx, dy, _ = offset
            text = ax.annotate(
                point.label, (x_of(point), point.accuracy), xytext=(dx, dy),
                textcoords="offset points", ha=align, fontsize=8.5 * theme.scale,
                color=ink, **weight,
            )
            box = text.get_window_extent(renderer).expanded(1.04, 1.15)
            own = tuple(ax.transData.transform((x_of(point), point.accuracy)))
            cost = overlap(box, (float(own[0]), float(own[1])))
            if best is None or cost < best[0]:
                best = (cost, box, offset)
            text.remove()
            if cost == 0:
                break
        assert best is not None
        if skip_crowded and best[0] > 0:
            continue
        _, box, (dx, dy, align) = best
        ax.annotate(point.label, (x_of(point), point.accuracy), xytext=(dx, dy),
                    textcoords="offset points", ha=align, fontsize=8.5 * theme.scale,
                    color=ink, **weight)
        taken.append(box)


def _panel(
    ax: Axes,
    points: list[Point],
    x_of: Callable[[Point], float],
    title: str,
    x_label: str,
    x_unit: tuple[str, str],
    theme: Theme,
) -> None:
    size = theme.scale
    ax.set_facecolor(theme.surface)
    # Baseline squares are drawn larger and underneath, so a shared spot still shows both.
    for learned, color, marker, area in (
        (False, theme.baseline, "s", 110), (True, theme.learned, "o", 70)
    ):
        group = [point for point in points if point.learned == learned]
        ax.scatter(
            [x_of(point) for point in group], [point.accuracy for point in group],
            s=area * size * size, marker=marker, color=color, edgecolors=theme.surface,
            linewidths=2 * size, zorder=3 + learned, clip_on=False,
            label="Learned router" if learned else "Baselines",
        )
    xs = [x_of(point) for point in points]
    ys = [point.accuracy for point in points]
    span = max(xs) or 1.0
    ax.set_xlim(-0.05 * span, span * 1.42)  # room for labels right of the rightmost points
    low, high = min(ys), max(ys)
    ax.set_ylim(max(0.0, (low // 5) * 5 - 2), min(100.0, high + 3.5))
    ax.yaxis.set_major_locator(MultipleLocator(5))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    ax.xaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
    ticks = [tick for tick in ax.get_xticks() if tick >= 0]
    step = f"{ticks[1] - ticks[0]:g}" if len(ticks) > 1 else "1"
    prefix, suffix = x_unit
    # As many decimals as the tick step needs (2.5 s, $0.025); whole cents at least for cost.
    decimals = max(len(step.partition(".")[2]), 2 if prefix == "$" else 0)
    ax.xaxis.set_major_formatter(FuncFormatter(
        lambda value, _: "" if value < 0 else f"{prefix}{value:.{decimals}f}{suffix}"
    ))
    ax.grid(True, color=theme.grid, linewidth=0.8 * size, linestyle="-")
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(theme.axis)
        ax.spines[side].set_linewidth(0.8 * size)
    ax.tick_params(colors=theme.muted, labelsize=8.5 * size, length=0)
    if title:
        ax.set_title(title, loc="left", fontsize=10.5 * size, color=theme.ink,
                     fontweight="semibold", pad=8)
    ax.set_xlabel(x_label, fontsize=9 * size, color=theme.ink_secondary)
    ax.set_ylabel("Correct answers", fontsize=9 * size, color=theme.ink_secondary)
    ax.figure.canvas.draw()
    _place_labels(ax, points, x_of, theme)


def figure(
    strategies: list[LearnedStrategyOutcome],
    prompts: int,
    subtitle: str,
    title: str,
    x_of: Callable[[Point], float],
    x_label: str,
    x_unit: tuple[str, str],
    out: Path,
    theme: Theme = LIGHT,
) -> list[Path]:
    """All four panels with a heading (docs), or the all-prompts panel alone (slides)."""
    slide = theme is SLIDE
    present = set(next(iter(strategies)).by_task) if strategies else set()
    panels = PANELS[:1] if slide else [
        (task, name) for task, name in PANELS if task is None or task in present
    ]
    fig, grid = plt.subplots(
        1 if slide else 2, 1 if slide else 2, figsize=(9.2, 6.3) if slide else (12, 8.2),
        facecolor=theme.surface, squeeze=False,
    )
    axes = list(grid.flat)
    for unused in axes[len(panels):]:  # a task group with no prompts gets no panel
        fig.delaxes(unused)
    axes = axes[: len(panels)]
    for ax, (task, name) in zip(axes, panels, strict=True):
        count = prompts if task is None else next(iter(strategies)).by_task[task].prompts
        _panel(ax, _points(strategies, task), x_of,
               "" if slide else f"{name} · {count} prompts", x_label, x_unit, theme)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper right", frameon=False, fontsize=9.5 * theme.scale,
               ncol=2, labelcolor=theme.ink_secondary,
               bbox_to_anchor=(0.985, 0.995 if slide else 0.985))
    if slide:
        fig.tight_layout(rect=(0, 0, 1, 0.93))
    else:
        fig.suptitle(title, x=0.015, y=0.975, ha="left", fontsize=13, color=theme.ink,
                     fontweight="semibold")
        fig.text(0.015, 0.935, subtitle, fontsize=9, color=theme.muted)
        fig.tight_layout(rect=(0, 0, 1, 0.92), h_pad=2.2, w_pad=2.5)
    for ax in axes:  # tight_layout moved the axes, so place the labels again
        for text in list(ax.texts):
            text.remove()
    fig.canvas.draw()
    for ax, (task, _) in zip(axes, panels, strict=True):
        _place_labels(ax, _points(strategies, task), x_of, theme)
    written = []
    for suffix in (".png", ".svg"):
        path = out.with_suffix(suffix)
        fig.savefig(path, dpi=160 if not slide else 220, facecolor=theme.surface,
                    metadata={"Date": None} if suffix == ".svg" else {"Software": None})
        written.append(path)
    plt.close(fig)
    return written


def write_pair(
    strategies: list[LearnedStrategyOutcome],
    prompts: int,
    subtitle: str,
    noun: str,
    stem: str,
    out_dir: Path,
    theme: Theme = LIGHT,
) -> list[Path]:
    """The accuracy-cost and accuracy-latency figures for one evaluation."""
    out_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["svg.hashsalt"] = stem  # fixed element IDs, so reruns are identical
    written = figure(
        strategies, prompts, subtitle, f"Accuracy against cost on {noun}",
        lambda point: point.cost, "Total paid cost (USD)", ("$", ""),
        out_dir / f"{stem}-accuracy-cost", theme,
    )
    written += figure(
        strategies, prompts, subtitle, f"Accuracy against response time on {noun}",
        lambda point: point.latency_s, "Median latency (seconds)", ("", " s"),
        out_dir / f"{stem}-accuracy-latency", theme,
    )
    return written


# Robustness and priority sweep (week of Nov 26). Balanced has no panel of its own; the
# subtitle says so when it chooses as fastest does in every scenario.
PRIORITY_PANELS = [("quality", "Best quality"), ("cost", "Lowest cost"), ("latency", "Fastest")]
REFERENCE = "fixed_strongest"
# Multi-panel figures on a slide use a smaller step up than the one-panel comparison.
SLIDE_PANEL_SCALE = 1.3


@dataclass(frozen=True)
class Dumbbell:
    """One scenario in one priority panel: the router told about the change, the same router
    with its old estimates, and the always-strongest baseline (None where a result is missing)."""

    title: str
    observed: bool
    told: float | None
    old: float | None
    reference: float | None


def _dumbbells(
    report: RobustnessReport, priority: str, value: Callable[[ScenarioStrategy], float]
) -> list[Dumbbell]:
    rows = []
    for result in report.scenarios:
        found = {item.strategy_id: value(item) for item in result.strategies}
        rows.append(Dumbbell(
            result.scenario.title, result.scenario.observed, found.get(f"learned:{priority}"),
            found.get(f"learned_frozen:{priority}"), found.get(REFERENCE),
        ))
    return rows


def _balanced_matches_fastest(report: RobustnessReport) -> bool:
    def outcome(result_strategies: list[ScenarioStrategy], strategy_id: str) -> object:
        item = next((entry for entry in result_strategies if entry.strategy_id == strategy_id),
                    None)
        return None if item is None else (item.correct, item.total_cost_usd,
                                          item.median_latency_ms)

    return all(
        outcome(result.strategies, f"{kind}:balanced") == outcome(result.strategies,
                                                                  f"{kind}:latency")
        for result in report.scenarios
        for kind in ("learned", "learned_frozen")
    )


def _frame(
    ax: Axes, theme: Theme, grid_axis: Literal["both", "x", "y"], left_spine: bool = True
) -> None:
    """The comparison panels' look: hairline grid on one axis, two quiet spines, no ticks."""
    size = theme.scale
    ax.set_facecolor(theme.surface)
    ax.grid(True, axis=grid_axis, color=theme.grid, linewidth=0.8 * size, linestyle="-")
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_visible(left_spine)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(theme.axis)
        ax.spines[side].set_linewidth(0.8 * size)
    ax.tick_params(colors=theme.muted, labelsize=8.5 * size, length=0)


def _dollars(value: float) -> str:
    if value >= 1:
        return f"${value:.0f}"
    return f"${value:.{max(0, round(-math.log10(value)))}f}"


def _cost_axis(ax: Axes, costs: list[float], theme: Theme) -> Callable[[float], float]:
    """A log axis for billed cost, with free ($0) drawn one decade left of the cheapest paid
    value, past a break in the axis line. Returns where a cost sits on the axis."""
    positive = [cost for cost in costs if cost > 0]
    low = math.floor(math.log10(min(positive))) if positive else -3
    zero = 10.0 ** (low - 1)
    right = (max(positive) if positive else 10.0**low) * 1.8
    ax.set_xscale("log")
    ax.set_xlim(zero / 10**0.35, right)
    ticks = [zero] + [10.0**power for power in range(low, math.floor(math.log10(right)) + 1)]
    ax.xaxis.set_major_locator(FixedLocator(ticks))
    ax.xaxis.set_minor_locator(NullLocator())
    ax.xaxis.set_major_formatter(FuncFormatter(
        lambda value, _: "$0" if value <= zero * 1.001 else _dollars(value)
    ))
    # The axis line breaks between $0 and the first decade, marked by two short slashes.
    size = theme.scale
    ax.spines["bottom"].set_visible(False)
    gap = (zero * 10**0.32, zero * 10**0.68)
    left, right_edge = ax.get_xlim()
    along_bottom = ax.get_xaxis_transform()
    for start, end in ((left, gap[0]), (gap[1], right_edge)):
        ax.plot([start, end], [0, 0], transform=along_bottom, color=theme.axis,
                linewidth=0.8 * size, solid_capstyle="butt", clip_on=False, zorder=5)
    ax.plot(list(gap), [0, 0], transform=along_bottom, linestyle="",
            marker=MarkerPath([(-1, -2), (1, 2)]), markersize=7 * size,
            markeredgewidth=0.9 * size, color=theme.muted, clip_on=False, zorder=5)
    return lambda cost: cost if cost > 0 else zero


def _dumbbell_panel(
    ax: Axes, rows: list[Dumbbell], position: Callable[[float], float], theme: Theme
) -> None:
    size = theme.scale
    for index, row in enumerate(rows):
        ring = theme.surface
        if row.observed:
            ax.axhspan(index - 0.5, index + 0.5, color=theme.band, linewidth=0, zorder=0.1)
            ring = theme.band
        if row.reference is not None:
            ax.scatter([position(row.reference)], [index], marker="|", s=150 * size * size,
                       color=theme.muted, alpha=0.6, linewidths=1.6 * size, zorder=2)
        if row.told is not None and row.old is not None:
            ax.plot([position(row.told), position(row.old)], [index, index], color=theme.axis,
                    linewidth=2 * size, solid_capstyle="round", zorder=2.5)
        # The square is drawn larger and underneath, so a shared spot still shows both.
        for value, marker, color, area, layer in (
            (row.old, "s", theme.baseline, 130, 3), (row.told, "o", theme.learned, 64, 4)
        ):
            if value is not None:
                ax.scatter([position(value)], [index], marker=marker, s=area * size * size,
                           color=color, edgecolors=ring, linewidths=2 * size, zorder=layer,
                           clip_on=False)


def _legend_handles(theme: Theme) -> list[Artist]:
    size = theme.scale
    return [
        Line2D([], [], marker="o", markersize=math.sqrt(64) * size, linestyle="",
               markerfacecolor=theme.learned, markeredgecolor=theme.surface,
               markeredgewidth=1.5 * size, label="Router told about the change"),
        Line2D([], [], marker="s", markersize=math.sqrt(130) * size, linestyle="",
               markerfacecolor=theme.baseline, markeredgecolor=theme.surface,
               markeredgewidth=1.5 * size, label="Same router, old estimates"),
        Line2D([], [], marker="|", markersize=math.sqrt(150) * size, linestyle="",
               color=theme.muted, alpha=0.6, markeredgewidth=1.6 * size,
               label="Always strongest model"),
        Patch(facecolor=theme.band, edgecolor=theme.grid, linewidth=0.8 * size,
              label="Change that really happened"),
    ]


def _heading(fig: Figure, title: str, subtitle: str, theme: Theme) -> None:
    """Title and subtitle at fixed distances from the top edge, whatever the figure height."""
    height = fig.get_figheight()
    fig.suptitle(title, x=0.015, y=1 - 0.2 / height, ha="left", fontsize=13, color=theme.ink,
                 fontweight="semibold")
    fig.text(0.015, 1 - 0.53 / height, subtitle, fontsize=9, color=theme.muted)


def _save(fig: Figure, out: Path, theme: Theme, slide: bool) -> list[Path]:
    written = []
    for suffix in (".png", ".svg"):
        path = out.with_suffix(suffix)
        fig.savefig(path, dpi=220 if slide else 160, facecolor=theme.surface,
                    metadata={"Date": None} if suffix == ".svg" else {"Software": None})
        written.append(path)
    plt.close(fig)
    return written


def robustness_figure(
    report: RobustnessReport,
    measure: str,
    title: str,
    subtitle: str,
    out: Path,
    theme: Theme = LIGHT,
) -> list[Path]:
    """One row per scenario and one panel per priority; ``measure`` is "correct" or "cost"."""
    slide = theme is SLIDE
    style = replace(theme, scale=SLIDE_PANEL_SCALE) if slide else theme
    size = style.scale
    cost = measure == "cost"

    def value(item: ScenarioStrategy) -> float:
        return item.total_cost_usd if cost else float(item.correct)

    panels = [
        (name, _dumbbells(report, priority, value)) for priority, name in PRIORITY_PANELS
    ]
    count = len(report.scenarios)
    height = 0.55 * count + 3.0 if slide else 0.42 * count + 2.7
    fig, grid = plt.subplots(1, len(panels), sharey=True, squeeze=False,
                             figsize=(15.5 if slide else 13, height), facecolor=style.surface)
    axes = list(grid.flat)
    values = [
        point for _, rows in panels for row in rows
        for point in (row.told, row.old, row.reference) if point is not None
    ]
    for ax, (name, rows) in zip(axes, panels, strict=True):
        _frame(ax, style, "x", left_spine=False)
        position: Callable[[float], float] = _same
        if cost:
            position = _cost_axis(ax, values, style)
            label = f"Billed cost for {report.prompts} prompts (USD, log scale)"
        else:
            low = min(values, default=0.0)
            ax.set_xlim(max(0.0, low - 0.06 * (report.prompts - low)), report.prompts * 1.02)
            ax.xaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10],
                                                   integer=True))
            label = f"Right answers (of {report.prompts})"
        _dumbbell_panel(ax, rows, position, style)
        ax.set_title(name, loc="left", fontsize=10.5 * size, color=style.ink,
                     fontweight="semibold", pad=8)
        ax.set_xlabel(label, fontsize=9 * size, color=style.ink_secondary)
    first_rows = panels[0][1]
    axes[0].set_ylim(count - 0.5, -0.5)
    axes[0].set_yticks(range(count))
    axes[0].set_yticklabels([row.title for row in first_rows], fontsize=9 * size,
                            color=style.ink_secondary)
    for tick, row in zip(axes[0].get_yticklabels(), first_rows, strict=True):
        if row.observed:
            tick.set_color(style.ink)
            tick.set_fontweight("semibold")
    legend_top = 0.15 if slide else 0.68  # inches below the top edge
    fig.legend(handles=_legend_handles(style), loc="upper left", frameon=False,
               fontsize=9.5 * size, ncol=4, labelcolor=style.ink_secondary,
               bbox_to_anchor=(0.008, 1 - legend_top / height), columnspacing=2.0)
    fig.tight_layout(rect=(0, 0, 1, 1 - (legend_top + 0.4 * size) / height), w_pad=2.5)
    if not slide:  # after the layout, which would otherwise make room for the title twice
        _heading(fig, title, subtitle, style)
    return _save(fig, out, style, slide)


def _same(value: float) -> float:
    return value


def _billed(point: PrioritySweepPoint) -> float:
    return point.total_cost_usd


def _seconds(point: PrioritySweepPoint) -> float:
    return (point.median_latency_ms or 0.0) / 1000


def _sweep_labels(
    ax: Axes, xs: list[float], ys: list[float], weights: list[float], theme: Theme
) -> tuple[list[Point], list[Bbox]]:
    """One label per spot as drawn: consecutive sweep points within a marker of each other
    share a label, the range of their weights. Returns the labeled points (x position kept in
    ``Point.cost``) and the boxes the labels must avoid: the other markers and the line."""
    shown = [
        (float(x), float(y))
        for x, y in (ax.transData.transform((x, y)) for x, y in zip(xs, ys, strict=True))
    ]
    reach = 7 * theme.scale
    groups: list[list[int]] = []
    for index, here in enumerate(shown):
        if groups and math.dist(here, shown[groups[-1][0]]) <= reach:
            groups[-1].append(index)
        else:
            groups.append([index])
    points = []
    for group in groups:
        first, last = f"{weights[group[0]]:g}", f"{weights[group[-1]]:g}"
        text = first if first == last else f"{first}–{last}"
        points.append(Point(f"w = {text}", True, ys[group[0]], xs[group[0]], 0.0))
    obstacles = [
        Bbox.from_extents(x - reach, y - reach, x + reach, y + reach)
        for group in groups for x, y in (shown[index] for index in group[1:])
    ]
    half = 1.5 * theme.scale
    for (x0, y0), (x1, y1) in zip(shown, shown[1:], strict=False):
        steps = max(1, int(math.dist((x0, y0), (x1, y1)) // (2 * half)))
        for step in range(steps + 1):
            x, y = x0 + (x1 - x0) * step / steps, y0 + (y1 - y0) * step / steps
            obstacles.append(Bbox.from_extents(x - half, y - half, x + half, y + half))
    return points, obstacles


def sweep_figure(
    report: RobustnessReport, title: str, subtitle: str, out: Path, theme: Theme = LIGHT
) -> list[Path]:
    """Accuracy against billed cost as the cost weight rises, and against median time as the
    latency weight rises (the quality weight stays 1, the others 0)."""
    slide = theme is SLIDE
    style = replace(theme, scale=SLIDE_PANEL_SCALE) if slide else theme
    size = style.scale
    height = 7.0 if slide else 5.6
    fig, grid = plt.subplots(1, 2, sharey=True, squeeze=False,
                             figsize=(14 if slide else 12, height), facecolor=style.surface)
    axes = list(grid.flat)
    placed: list[tuple[Axes, list[float], list[float], list[float]]] = []
    accuracies = [point.accuracy * 100 for point in report.priority_sweep]
    for ax, axis in zip(axes, ("cost", "latency"), strict=True):
        sweep = sorted(
            (point for point in report.priority_sweep
             if point.axis == axis and (axis == "cost" or point.median_latency_ms is not None)),
            key=lambda point: point.weight,
        )
        _frame(ax, style, "both")
        raw = _billed if axis == "cost" else _seconds
        position: Callable[[float], float] = _same
        if axis == "cost":
            position = _cost_axis(ax, [raw(point) for point in sweep], style)
            label = f"Billed cost for {report.prompts} prompts (USD, log scale)"
        else:
            ax.set_xlim(0, max((raw(point) for point in sweep), default=1.0) * 1.25)
            ax.xaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
            ax.xaxis.set_major_formatter(FuncFormatter(
                lambda value, _: "" if value < 0 else f"{value:g} s"
            ))
            label = "Median latency (seconds)"
        xs = [position(raw(point)) for point in sweep]
        ys = [point.accuracy * 100 for point in sweep]
        ax.plot(xs, ys, color=style.learned, linewidth=2 * size, solid_joinstyle="round",
                solid_capstyle="round", zorder=2)
        ax.scatter(xs, ys, s=70 * size * size, marker="o", color=style.learned,
                   edgecolors=style.surface, linewidths=2 * size, zorder=3, clip_on=False)
        weights = [point.weight for point in sweep]
        span = f" from {min(weights):g} to {max(weights):g}" if weights else ""
        ax.set_title(f"{axis.capitalize()} weight w{span}", loc="left", fontsize=10.5 * size,
                     color=style.ink, fontweight="semibold", pad=8)
        ax.set_xlabel(label, fontsize=9 * size, color=style.ink_secondary)
        placed.append((ax, xs, ys, weights))
    low, high = min(accuracies, default=0.0), max(accuracies, default=100.0)
    axes[0].set_ylim(max(0.0, low - 1.5), min(100.0, high + 2.0))
    axes[0].yaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
    axes[0].yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    axes[0].set_ylabel("Correct answers", fontsize=9 * size, color=style.ink_secondary)
    fig.tight_layout(rect=(0, 0, 1, 1 - (0.1 if slide else 0.75) / height), w_pad=3.0)
    if not slide:
        _heading(fig, title, subtitle, style)
    fig.canvas.draw()  # labels are placed in the final layout's pixels
    for ax, xs, ys, weights in placed:
        points, obstacles = _sweep_labels(ax, xs, ys, weights, style)
        _place_labels(ax, points, lambda point: point.cost, style, skip_crowded=True,
                      obstacles=obstacles)
    return _save(fig, out, style, slide)


# The scenarios the scoring fix was built for: (scenario, priority, extra measure, panel title).
FIX_SCENARIOS = [
    ("ovh_latency_x3", "latency", "time", "Slowest three models 3x slower, fastest setting"),
    ("gemini_price_x4", "cost", "cost", "Most expensive model 4x pricier, lowest-cost setting"),
    ("free_outage_50", "cost", "cost", "Free remote models fail 50%, lowest-cost setting"),
    ("gemma_mercury_unavailable", "latency", "time",
     "Gemma 4 26B and Mercury 3 unavailable, fastest setting"),
]
FIX_ROWS = ("Frozen scoring", "Fixed scoring")


def _fix_dumbbells(
    evaluation: ScoringFixEvaluation, scenario_id: str, priority: str,
    value: Callable[[ScenarioStrategy], float],
) -> list[Dumbbell]:
    rows = []
    for report in (evaluation.frozen, evaluation.fixed):
        result = next(item for item in report.scenarios
                      if item.scenario.scenario_id == scenario_id)
        found = {item.strategy_id: value(item) for item in result.strategies}
        rows.append(Dumbbell(
            result.scenario.title, result.scenario.observed, found[f"learned:{priority}"],
            found[f"learned_frozen:{priority}"], None,
        ))
    return rows


def scoring_fix_figure(
    evaluation: ScoringFixEvaluation, title: str, subtitle: str, out: Path, theme: Theme = LIGHT
) -> list[Path]:
    """Frozen and fixed scoring, told and with old estimates, in each scenario the fix targets:
    right answers on the left, then median time or billed cost on the right."""
    slide = theme is SLIDE
    style = replace(theme, scale=SLIDE_PANEL_SCALE) if slide else theme
    size = style.scale
    count = len(FIX_SCENARIOS)
    height = 1.45 * count + 2.0 if slide else 1.15 * count + 1.9
    fig, grid = plt.subplots(count, 2, sharey=True, squeeze=False,
                             figsize=(15.5 if slide else 13, height), facecolor=style.surface)
    for row_index, (scenario_id, priority, extra, panel_title) in enumerate(FIX_SCENARIOS):
        measures: list[tuple[str, Callable[[ScenarioStrategy], float]]] = [
            ("correct", lambda item: float(item.correct)),
            (extra, (lambda item: item.total_cost_usd) if extra == "cost"
             else (lambda item: (item.median_latency_ms or 0.0) / 1000)),
        ]
        for column, (measure, value) in enumerate(measures):
            ax = grid[row_index][column]
            rows = _fix_dumbbells(evaluation, scenario_id, priority, value)
            numbers = [point for row in rows for point in (row.told, row.old)
                       if point is not None]
            _frame(ax, style, "x", left_spine=False)
            position: Callable[[float], float] = _same
            if measure == "cost":
                position = _cost_axis(ax, numbers, style)
                label = f"Billed cost for {evaluation.prompts} prompts (USD, log scale)"
            elif measure == "time":
                ax.set_xlim(0, max(numbers) * 1.2)
                ax.xaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10]))
                ax.xaxis.set_major_formatter(FuncFormatter(
                    lambda tick, _: "" if tick < 0 else f"{tick:g} s"
                ))
                label = "Median time (seconds)"
            else:
                low, high = min(numbers), max(numbers)
                pad = max(2.0, 0.08 * (high - low))
                ax.set_xlim(low - pad, min(float(evaluation.prompts), high + pad))
                ax.xaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10],
                                                       integer=True))
                label = f"Right answers (of {evaluation.prompts})"
            _dumbbell_panel(ax, rows, position, style)
            if column == 0:
                ax.set_title(panel_title, loc="left", fontsize=10 * size, color=style.ink,
                             fontweight="semibold", pad=6)
            ax.set_xlabel(label, fontsize=8.5 * size, color=style.ink_secondary)
    axes = [grid[index][0] for index in range(count)]
    axes[0].set_ylim(1.5, -0.5)
    axes[0].set_yticks(range(len(FIX_ROWS)))
    for ax in axes:
        ax.set_yticklabels(FIX_ROWS, fontsize=9 * size, color=style.ink_secondary)
    handles = [handle for handle in _legend_handles(style)
               if handle.get_label() != "Always strongest model"]
    legend_top = 0.15 if slide else 0.68
    fig.legend(handles=handles, loc="upper left", frameon=False, fontsize=9.5 * size, ncol=3,
               labelcolor=style.ink_secondary,
               bbox_to_anchor=(0.008, 1 - legend_top / height), columnspacing=2.0)
    fig.tight_layout(rect=(0, 0, 1, 1 - (legend_top + 0.4 * size) / height), w_pad=2.5,
                     h_pad=1.2)
    if not slide:
        _heading(fig, title, subtitle, style)
    return _save(fig, out, style, slide)


def write_scoring_fix(
    report: ScoringFixReport, out_dir: Path, theme: Theme = LIGHT
) -> list[Path]:
    """The scoring-fix figure for the fresh prompts."""
    fresh = next(item for item in report.evaluations if item.evaluation_id == "final")
    out_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams["svg.fonttype"] = "none"
    plt.rcParams["svg.hashsalt"] = "scoring-fix-robustness"
    subtitle = (
        f"{fresh.prompts} fresh prompts, replayed under each change. The fixed scoring divides "
        "cost and time by fixed references and weighs reliability; the frozen router does not."
    )
    return scoring_fix_figure(
        fresh, "Fixing the scoring flaw: right answers, time and cost under change", subtitle,
        out_dir / "scoring-fix-robustness", theme,
    )


def write_robustness(
    report: FinalEvaluationReport, out_dir: Path, theme: Theme = LIGHT
) -> list[Path]:
    """The robustness and priority-sweep figures for the fresh prompts."""
    fresh = next((item for item in report.robustness if item.evaluation_id == "final"), None)
    if fresh is None:
        raise ValueError("The report has no robustness results for the fresh prompts")
    out_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams["svg.fonttype"] = "none"
    balanced = (" Balanced matches fastest in every scenario."
                if _balanced_matches_fastest(fresh) else "")
    subtitle = (
        f"{fresh.prompts} fresh prompts, replayed under each change. Hypothetical changes come "
        f"on top of the live catalog of 2026-11-13.{balanced}"
    )
    written = []
    for stem, measure, noun in (
        ("final-robustness", "correct", "Right answers"),
        ("final-robustness-cost", "cost", "Billed cost"),
    ):
        plt.rcParams["svg.hashsalt"] = stem  # fixed element IDs, so reruns are identical
        written += robustness_figure(
            fresh, measure, f"{noun} when conditions change, on the fresh prompts", subtitle,
            out_dir / stem, theme,
        )
    plt.rcParams["svg.hashsalt"] = "final-priority-sweep"
    written += sweep_figure(
        fresh, "Trading accuracy for cost and for speed, on the fresh prompts",
        f"{fresh.prompts} fresh prompts. The quality weight stays 1 while one other weight w "
        "rises and the rest stay 0; points are labeled with w where the label fits.",
        out_dir / "final-priority-sweep", theme,
    )
    return written


# Overview figures for the README and the final report: every model, where each setting sends
# the fresh prompts, what the router got wrong, and the provider changes behind the scenarios.
ROUTER_SETTINGS = [("quality", "best quality"), ("cost", "lowest cost"), ("latency", "fastest")]
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _fresh_set(evaluations: list[EvaluationSet]) -> EvaluationSet:
    found = next((item for item in evaluations if item.evaluation_id == "final"), None)
    if found is None:
        raise ValueError("The report has no evaluation on the fresh prompts")
    return found


def _inside_ink(fill: str) -> str:
    """Text inside a fill: near-black where the fill's screen luminance is above 0.34, white
    below, the luminance at which APCA rates the two the same (white on the gray, the orange and
    blue step 350 and darker; near-black on the aqua and blue step 300)."""
    red, green, blue = to_rgb(fill)
    luminance = 0.2126729 * red**2.4 + 0.7151522 * green**2.4 + 0.0721750 * blue**2.4
    return INSIDE_DARK if luminance > 0.34 else INSIDE_LIGHT


def _money(value: float) -> str:
    """A billed amount as the report writes it: $0.806, $0.400, $0.0026."""
    if value <= 0:
        return "$0"
    if value >= 0.1:
        return f"${value:.3f}"
    return f"${value:.{1 - math.floor(math.log10(value))}f}"


def _short_date(when: date) -> str:
    return f"{MONTHS[when.month - 1]} {when.day}"


@dataclass(frozen=True)
class LandscapeModel:
    """One model of the wide study on the fresh prompts."""

    model_id: str
    display_name: str
    correct: int
    cost_usd: float
    added: bool  # added by the study; otherwise in the frozen router's pool


def _landscape(wide: PoolStudyReport) -> tuple[list[LandscapeModel], list[str]]:
    """The models with answers on the fresh prompts, and the names of those whose every call
    failed (no point to plot)."""
    fresh = _fresh_set(wide.evaluations)
    added = {model.id for model in wide.added}
    shown: list[LandscapeModel] = []
    left_out: list[str] = []
    for row in fresh.matrix:
        if row.failed_calls >= row.prompts:
            left_out.append(row.display_name)
            continue
        shown.append(LandscapeModel(row.model_id, row.display_name, row.correct, row.cost_usd,
                                    row.model_id in added))
    return shown, left_out


def _router_points(fresh: EvaluationSet) -> list[Point]:
    """The frozen router's settings on the fresh prompts (billed cost kept in ``Point.cost``)."""
    found = {item.strategy_id: item for item in fresh.strategies}
    return [
        Point(f"Router · {name}", True, float(found[f"learned:{priority}"].correct),
              found[f"learned:{priority}"].total_cost_usd, 0.0)
        for priority, name in ROUTER_SETTINGS
    ]


def landscape_figure(
    models: list[LandscapeModel],
    routers: list[Point],
    prompts: int,
    title: str,
    subtitle: str,
    out: Path,
    theme: Theme = LIGHT,
) -> list[Path]:
    """Right answers against billed cost for every model, the router's settings on top."""
    slide = theme is SLIDE
    style = replace(theme, scale=SLIDE_PANEL_SCALE) if slide else theme
    size = style.scale
    height = 8.4 if slide else 7.2
    fig, ax = plt.subplots(figsize=(15.5 if slide else 12, height), facecolor=style.surface)
    _frame(ax, style, "both")
    position = _cost_axis(ax, [model.cost_usd for model in models]
                          + [router.cost for router in routers], style)
    # Models in neutral ink: the frozen pool filled, the added models hollow and diamond-shaped
    # (see-through, so a model one answer away still shows underneath).
    for added, marker, area in ((False, "o", 46), (True, "D", 34)):
        group = [model for model in models if model.added == added]
        ax.scatter(
            [position(model.cost_usd) for model in group], [model.correct for model in group],
            s=area * size * size, marker=marker, zorder=3, clip_on=False,
            facecolors="none" if added else style.ink_secondary,
            edgecolors=style.ink_secondary if added else style.surface,
            linewidths=(1.4 if added else 1.5) * size,
        )
    ax.scatter([position(router.cost) for router in routers],
               [router.accuracy for router in routers], s=80 * size * size, marker="o",
               color=style.learned, edgecolors=style.surface, linewidths=2 * size, zorder=4,
               clip_on=False)
    values = [float(model.correct) for model in models] + [router.accuracy for router in routers]
    ax.set_ylim((min(values) // 10) * 10 - 3, max(values) + 4)
    ax.yaxis.set_major_locator(MultipleLocator(10))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}"))
    ax.set_xlabel(f"Billed cost for {prompts} prompts (USD, log scale)", fontsize=9 * size,
                  color=style.ink_secondary)
    ax.set_ylabel(f"Right answers (of {prompts})", fontsize=9 * size, color=style.ink_secondary)
    handles: list[Artist] = [
        Line2D([], [], marker="o", markersize=math.sqrt(46) * size, linestyle="",
               markerfacecolor=style.ink_secondary, markeredgecolor=style.surface,
               markeredgewidth=1.5 * size, label="In the frozen router's pool"),
        Line2D([], [], marker="D", markersize=math.sqrt(34) * size, linestyle="",
               markerfacecolor="none", markeredgecolor=style.ink_secondary,
               markeredgewidth=1.4 * size, label="Added in the wide study"),
        Line2D([], [], marker="o", markersize=math.sqrt(80) * size, linestyle="",
               markerfacecolor=style.learned, markeredgecolor=style.surface,
               markeredgewidth=1.5 * size, label="Frozen router, one point per setting"),
    ]
    legend_top = 0.15 if slide else 0.68  # inches below the top edge
    fig.legend(handles=handles, loc="upper left", frameon=False, fontsize=9.5 * size, ncol=3,
               labelcolor=style.ink_secondary, bbox_to_anchor=(0.008, 1 - legend_top / height),
               columnspacing=2.0)
    fig.tight_layout(rect=(0, 0, 1, 1 - (legend_top + 0.4 * size) / height))
    if not slide:
        _heading(fig, title, subtitle, style)
    fig.canvas.draw()  # labels are placed in the final layout's pixels
    points = [
        Point(model.display_name, False, float(model.correct), position(model.cost_usd), 0.0)
        for model in models
    ] + [replace(router, cost=position(router.cost)) for router in routers]
    _place_labels(ax, points, lambda point: point.cost, style,
                  emphasis=lambda point: point.learned)
    return _save(fig, out, style, slide)


# Rows of the routing-mix grid: (strategy, label, group). Groups get a little space between them.
MIX_ROWS = [
    ("fixed_strongest", "Always strongest", 0),
    ("rule_balanced", "Rule-based router", 0),
    ("learned:quality", "Router · best quality", 1),
    ("learned:cost", "Router · lowest cost", 1),
    ("learned:latency", "Router · fastest", 1),
    ("oracle:quality", "Oracle · best quality", 2),
]


@dataclass(frozen=True)
class MixRow:
    label: str
    group: int
    counts: dict[str, int]  # model ID -> prompts sent there


@dataclass(frozen=True)
class MixColumn:
    model_id: str
    display_name: str
    correct: int  # right answers on the fresh prompts when every prompt goes to this model


def _routing_mix(fresh: EvaluationSet) -> tuple[list[MixRow], list[MixColumn]]:
    """The grid's rows, and its columns: every model a row sends a prompt to, most right
    answers first. Fastest is labeled as balanced too when the two send prompts the same way."""
    found = {item.strategy_id: item for item in fresh.strategies + fresh.oracle}
    same = found["learned:balanced"].selected_models == found["learned:latency"].selected_models
    rows = [
        MixRow(label + (" = balanced" if strategy_id == "learned:latency" and same else ""),
               group, dict(found[strategy_id].selected_models))
        for strategy_id, label, group in MIX_ROWS
    ]
    used = {model for row in rows for model, count in row.counts.items() if count > 0}
    columns = sorted(
        (MixColumn(row.model_id, row.display_name, row.correct)
         for row in fresh.matrix if row.model_id in used),
        key=lambda column: (-column.correct, column.display_name),
    )
    return rows, columns


def routing_mix_figure(
    rows: list[MixRow],
    columns: list[MixColumn],
    prompts: int,
    title: str,
    subtitle: str,
    out: Path,
    theme: Theme = LIGHT,
) -> list[Path]:
    """Prompts each setting sends to each model, one sequential ramp, counts printed."""
    slide = theme is SLIDE
    style = replace(theme, scale=SLIDE_PANEL_SCALE) if slide else theme
    size = style.scale
    height = 6.6 if slide else 5.4
    fig, ax = plt.subplots(figsize=(15.5 if slide else 12, height), facecolor=style.surface)
    ax.set_facecolor(style.surface)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ramp = LinearSegmentedColormap.from_list("prompts", list(style.ramp))
    shade = Normalize(0, prompts)
    ys = [index + 0.35 * row.group for index, row in enumerate(rows)]
    for y, row in zip(ys, rows, strict=True):
        for column, model in enumerate(columns):
            count = row.counts.get(model.model_id, 0)
            if count <= 0:
                continue  # a model a setting never uses stays blank
            fill = to_hex(ramp(float(shade(count))))
            ax.add_patch(Rectangle((column + 0.025, y - 0.46), 0.95, 0.92, facecolor=fill,
                                   linewidth=0))
            ax.text(column + 0.5, y, f"{count}", ha="center", va="center_baseline",
                    fontsize=9.5 * size, color=_inside_ink(fill))
    ax.set_xlim(0, len(columns))
    ax.set_ylim(ys[-1] + 0.5, ys[0] - 0.5)
    ax.xaxis.tick_top()
    ax.set_xticks([column + 0.5 for column in range(len(columns))])
    ax.set_xticklabels(
        [f"{textwrap.fill(model.display_name, 16)}\n{model.correct} right" for model in columns],
        fontsize=8.5 * size, color=style.ink_secondary,
    )
    ax.set_yticks(ys)
    ax.set_yticklabels([row.label for row in rows], fontsize=9 * size,
                       color=style.ink_secondary)
    ax.tick_params(length=0, pad=6 * size)
    fig.tight_layout(rect=(0, 0, 1, 1 - (0.1 if slide else 0.75) / height))
    if not slide:
        _heading(fig, title, subtitle, style)
    return _save(fig, out, style, slide)


# Rows of the routing-error figure, and the three kinds of wrong answer, in stacking order.
ERROR_ROWS = [("cost", "Lowest cost"), ("quality", "Best quality"), ("latency", "Fastest")]
ERROR_KINDS = ("No model was right", "A pricier model was right", "Other avoidable")


@dataclass(frozen=True)
class ErrorRow:
    label: str
    wrong: int
    parts: tuple[int, int, int]  # in ERROR_KINDS order: unavoidable, under-routed, the rest
    over_routed: int
    extra_cost_usd: float


def _routing_errors(fresh: EvaluationSet) -> list[ErrorRow]:
    """The router's wrong answers at each priority, split by what any model could have done.
    Fastest is labeled as balanced too when the two have the same breakdown."""
    found = {item.strategy_id: item.overall for item in fresh.routing_errors}
    same = found.get("learned:balanced") == found.get("learned:latency")
    rows = []
    for priority, label in ERROR_ROWS:
        errors = found[f"learned:{priority}"]
        rest = errors.wrong - errors.unavoidable - errors.under_routed
        rows.append(ErrorRow(
            label + (" = balanced" if priority == "latency" and same else ""), errors.wrong,
            (errors.unavoidable, errors.under_routed, rest), errors.over_routed,
            errors.over_routing_extra_cost_usd,
        ))
    return rows


def routing_errors_figure(
    rows: list[ErrorRow], prompts: int, title: str, subtitle: str, out: Path,
    theme: Theme = LIGHT,
) -> list[Path]:
    """Stacked wrong answers per priority, and beside them, on their own axis, what
    over-routing cost."""
    slide = theme is SLIDE
    style = replace(theme, scale=SLIDE_PANEL_SCALE) if slide else theme
    size = style.scale
    height = 5.0 if slide else 4.3
    fig, grid = plt.subplots(1, 2, sharey=True, squeeze=False,
                             figsize=(15.5 if slide else 12, height), facecolor=style.surface,
                             gridspec_kw={"width_ratios": (3, 2)})
    left, right = grid[0]
    colors = (style.muted, style.baseline, style.third)
    thickness = 0.42
    segments: list[tuple[Rectangle, int, str]] = []
    for ax in (left, right):
        _frame(ax, style, "x", left_spine=False)
    for index, row in enumerate(rows):
        start = 0
        for count, color in zip(row.parts, colors, strict=True):
            if count > 0:  # the surface-colored edge is the gap between touching segments
                bars = left.barh(index, count, left=start, height=thickness, color=color,
                                 edgecolor=style.surface, linewidth=1.0 * size, zorder=3)
                segments.append((bars.patches[0], count, color))
            start += count
        left.annotate(f"{row.wrong} wrong", (row.wrong, index), xytext=(6 * size, 0),
                      textcoords="offset points", ha="left", va="center", fontsize=9 * size,
                      color=style.ink_secondary)
        right.barh(index, row.extra_cost_usd, height=thickness, color=style.learned,
                   linewidth=0, zorder=3)
        right.annotate(f"{_money(row.extra_cost_usd)} on {row.over_routed} over-routed prompts",
                       (row.extra_cost_usd, index), xytext=(6 * size, 0),
                       textcoords="offset points", ha="left", va="center", fontsize=9 * size,
                       color=style.ink_secondary)
    left.set_xlim(0, max(row.wrong for row in rows) * 1.3)
    left.xaxis.set_major_locator(MaxNLocator(nbins=6, steps=[1, 2, 2.5, 5, 10], integer=True))
    right.set_xlim(0, max(row.extra_cost_usd for row in rows) * 2.2)
    right.xaxis.set_major_locator(MaxNLocator(nbins=4, steps=[1, 2, 2.5, 5, 10]))
    right.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"${value:g}"))
    left.set_ylim(len(rows) - 0.5, -0.5)
    left.set_yticks(range(len(rows)))
    left.set_yticklabels([row.label for row in rows], fontsize=9 * size,
                         color=style.ink_secondary)
    for ax, name, label in (
        (left, "Wrong answers, by what another model did", f"Wrong answers (of {prompts})"),
        (right, "Extra paid for over-routing", "Extra billed cost (USD)"),
    ):
        ax.set_title(name, loc="left", fontsize=10.5 * size, color=style.ink,
                     fontweight="semibold", pad=8)
        ax.set_xlabel(label, fontsize=9 * size, color=style.ink_secondary)
    handles: list[Artist] = [Patch(facecolor=color, edgecolor="none", label=kind)
                             for kind, color in zip(ERROR_KINDS, colors, strict=True)]
    legend_top = 0.15 if slide else 0.68
    fig.legend(handles=handles, loc="upper left", frameon=False, fontsize=9.5 * size, ncol=3,
               labelcolor=style.ink_secondary, bbox_to_anchor=(0.008, 1 - legend_top / height),
               columnspacing=2.0)
    fig.tight_layout(rect=(0, 0, 1, 1 - (legend_top + 0.4 * size) / height), w_pad=3.0)
    if not slide:
        _heading(fig, title, subtitle, style)
    # Each segment carries its count only where the number fits inside with room to spare.
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()  # type: ignore[attr-defined]
    room = 4 * size * fig.dpi / 72
    for patch, count, color in segments:
        text = left.text(patch.get_x() + patch.get_width() / 2, patch.get_y()
                         + patch.get_height() / 2, f"{count}", ha="center",
                         va="center_baseline", fontsize=8.5 * size, color=_inside_ink(color),
                         zorder=4)
        width = patch.get_window_extent(renderer).width
        if text.get_window_extent(renderer).width + 2 * room > width:
            text.remove()
    return _save(fig, out, style, slide)


# The provider-changes timeline. The five changes, dated when they were found, are Table 17 in
# section 6.2 of docs/report/final-report.md, also recorded in docs/checkpoint-4-progress.md.
PROVIDER_CHANGES: tuple[tuple[date, str], ...] = (
    (date(2026, 10, 23), "Gemma 4 26B price rise (Checkpoint 2 price check refused paid calls)"),
    (date(2026, 11, 12), "Mercury 3 retired"),
    (date(2026, 11, 13), "Gemma 4 26B cheaper; a DeepSeek V4 Flash host gone"),
    (date(2026, 11, 26), "Gemma 4 26B's pinned host stopped serving it"),
    (date(2026, 12, 2), "Gemini 4 Argon and Carbon prices doubled"),
)
TIMELINE_SPAN = (date(2026, 9, 28), date(2026, 12, 5))
CHECKPOINTS = (
    (date(2026, 10, 1), "Checkpoint 1"),
    (date(2026, 10, 22), "Checkpoint 2"),
    (date(2026, 11, 12), "Checkpoint 3"),
    (date(2026, 12, 3), "Checkpoint 4"),
)
ROUTER_FROZEN = date(2026, 11, 3)
FRESH_RUNS = (date(2026, 11, 13), date(2026, 11, 14))


def _day(when: date) -> float:
    """Days since the timeline starts, at midday, so a one-day event sits inside its day."""
    return (when - TIMELINE_SPAN[0]).days + 0.5


def _overlap(box: Bbox, others: list[Bbox]) -> float:
    shared = 0.0
    for other in others:
        both = Bbox.intersection(box, other)
        shared += both.width * both.height if both is not None else 0.0
    return shared


def _wrap_phrases(text: str, width: int) -> str:
    """Wrap a label, breaking after a semicolon and before a parenthesis first."""
    lines: list[str] = []
    for phrase in re.split(r"(?<=;) | (?=\()", text):
        lines += textwrap.wrap(phrase, width)
    return "\n".join(lines)


def _change_label(
    ax: Axes, when: date, text: str, sign: int, length: float, align: str, style: Theme
) -> tuple[list[Text], Bbox]:
    """A change's date over its wrapped description, ``length`` points above (sign 1) or below
    (sign -1) its marker, starting (left) or ending (right) at the marker. Returns the texts
    and the block's display box."""
    size = style.scale
    renderer = ax.figure.canvas.get_renderer()  # type: ignore[attr-defined]
    per_point = ax.figure.dpi / 72
    anchor = (_day(when), 0.0)
    body = _wrap_phrases(text, 30)
    shift = (2 if align == "left" else -2) * size  # just clear of the stem

    def put(content: str, offset: float, header: bool) -> Text:
        return ax.annotate(
            content, anchor, xytext=(shift, offset), textcoords="offset points", ha=align,
            va="bottom" if sign > 0 else "top", fontsize=(9 if header else 8.5) * size,
            color=style.ink if header else style.ink_secondary, linespacing=1.3,
            fontweight="semibold" if header else "normal", annotation_clip=False,
        )

    gap = 1.5 * size
    if sign > 0:  # the block grows upward from the stem: description, then the date above it
        lower = put(body, length, False)
        upper = put(_short_date(when), length + lower.get_window_extent(renderer).height
                    / per_point + gap, True)
        texts = [upper, lower]
    else:  # the block grows downward: the date, then the description below it
        upper = put(_short_date(when), -length, True)
        lower = put(body, -length - upper.get_window_extent(renderer).height / per_point - gap,
                    False)
        texts = [upper, lower]
    box = Bbox.union([item.get_window_extent(renderer) for item in texts])
    return texts, box


def _timeline_labels(
    ax: Axes, style: Theme, notes: list[Bbox], marks: list[Bbox], lines: list[Bbox]
) -> list[float]:
    """Label each change at the end of a stem above or below its marker: the first spot (nearest
    level first, above before below, starting at the marker before ending there) that touches no
    other label, stem, annotation (``notes``) or marker (``marks``), crosses no vertical line
    (``lines``) and stays inside the plot, else the one that overlaps least. Returns each
    label's overlap in square pixels (0 when it is clear)."""
    size = style.scale
    renderer = ax.figure.canvas.get_renderer()  # type: ignore[attr-defined]
    per_point = ax.figure.dpi / 72
    frame = ax.get_window_extent(renderer)
    margin = 3 * size * per_point
    # Levels sit one tallest block apart, the first just clear of the markers.
    tallest = 0.0
    for when, text in PROVIDER_CHANGES:
        texts, box = _change_label(ax, when, text, 1, 0.0, "left", style)
        tallest = max(tallest, box.height / per_point)
        for item in texts:
            item.remove()
    levels = [(16 + index * 9) * size + index * tallest for index in range(3)]
    taken = list(notes)  # annotations and the labels placed so far
    stems: list[Bbox] = []
    overlaps = []
    for when, text in PROVIDER_CHANGES:
        x, y = ax.transData.transform((_day(when), 0.0))
        best: tuple[float, list[Text], Bbox, Bbox, int, float] | None = None
        for length in levels:
            for sign in (1, -1):
                for align in ("left", "right"):
                    texts, box = _change_label(ax, when, text, sign, length, align, style)
                    reach = y + sign * length * per_point
                    stem = Bbox.from_extents(x - margin / 2, min(y, reach), x + margin / 2,
                                             max(y, reach))
                    padded = box.padded(margin)
                    inside = frame.contains(box.x0, box.y0) and frame.contains(box.x1, box.y1)
                    cost = (_overlap(padded, taken + stems + marks) + _overlap(box, lines)
                            + _overlap(stem, taken) + (0.0 if inside else 1e9))
                    if best is None or cost < best[0]:
                        if best is not None:
                            for item in best[1]:
                                item.remove()
                        best = (cost, texts, padded, stem, sign, length)
                    else:
                        for item in texts:
                            item.remove()
                    if cost == 0:
                        break
                if best is not None and best[0] == 0:
                    break
            if best is not None and best[0] == 0:
                break
        assert best is not None
        cost, _, padded, stem, sign, length = best
        ax.annotate("", (_day(when), 0.0), xytext=(0, sign * (length - 2 * size)),
                    textcoords="offset points", annotation_clip=False,
                    arrowprops={"arrowstyle": "-", "color": style.axis,
                                "linewidth": 0.9 * size, "shrinkA": 0, "shrinkB": 0})
        taken.append(padded)
        stems.append(stem)
        overlaps.append(cost)
    return overlaps


def timeline_figure(title: str, subtitle: str, out: Path, theme: Theme = LIGHT) -> list[Path]:
    """The provider changes on a dated line, against the checkpoints (labeled ticks), the router
    freeze (a hairline) and the fresh-prompt runs (a band)."""
    slide = theme is SLIDE
    style = replace(theme, scale=SLIDE_PANEL_SCALE) if slide else theme
    size = style.scale
    height = 6.4 if slide else 5.2
    fig, ax = plt.subplots(figsize=(15.5 if slide else 13, height), facecolor=style.surface)
    ax.set_facecolor(style.surface)
    for spine in ax.spines.values():
        spine.set_visible(False)
    start, end = TIMELINE_SPAN
    ax.set_xlim(0, (end - start).days)
    ax.set_ylim(-1, 1)
    ax.set_yticks([])
    checkpoints = [_day(when) for when, _ in CHECKPOINTS]
    ax.set_xticks(checkpoints)
    ax.set_xticklabels([f"{name}\n{_short_date(when)}" for when, name in CHECKPOINTS],
                       fontsize=9 * size, color=style.ink_secondary)
    ax.tick_params(axis="x", length=0, pad=6 * size)
    ax.grid(True, axis="x", color=style.grid, linewidth=0.8 * size, linestyle="-")
    ax.set_axisbelow(True)
    first, last = FRESH_RUNS
    ax.axvspan(_day(first) - 0.5, _day(last) + 0.5, color=style.band, linewidth=0, zorder=0.5)
    ax.axvline(_day(ROUTER_FROZEN), color=style.axis, linewidth=0.9 * size, zorder=0.6)
    ax.axhline(0, color=style.axis, linewidth=1.2 * size, zorder=1)
    ax.scatter(checkpoints, [0.0] * len(checkpoints), marker="|", s=(13 * size) ** 2,
               color=style.ink_secondary, linewidths=1.3 * size, zorder=2)
    changes = [_day(when) for when, _ in PROVIDER_CHANGES]
    ax.scatter(changes, [0.0] * len(changes), marker="D", s=50 * size * size,
               color=style.baseline, edgecolors=style.surface, linewidths=1.5 * size, zorder=4,
               clip_on=False)
    notes = [
        ax.annotate(f"Router frozen\n{_short_date(ROUTER_FROZEN)}", (_day(ROUTER_FROZEN), 1.0),
                    xytext=(-5 * size, -4 * size), textcoords="offset points", ha="right",
                    va="top", fontsize=8.5 * size, color=style.muted, linespacing=1.3),
        ax.annotate(f"Fresh prompts run\n{_short_date(first)}–{last.day}",
                    (_day(last) + 0.5, 1.0), xytext=(5 * size, -4 * size),
                    textcoords="offset points", ha="left", va="top", fontsize=8.5 * size,
                    color=style.muted, linespacing=1.3),
    ]
    fig.tight_layout(rect=(0, 0, 1, 1 - (0.1 if slide else 0.75) / height))
    if not slide:
        _heading(fig, title, subtitle, style)
    fig.canvas.draw()  # labels are placed in the final layout's pixels
    renderer = fig.canvas.get_renderer()  # type: ignore[attr-defined]
    reach = 8 * size * fig.dpi / 72
    marks = [
        Bbox.from_extents(x - reach, y - reach, x + reach, y + reach)
        for x, y in (ax.transData.transform((day, 0.0)) for day in changes + checkpoints)
    ]
    frame = ax.get_window_extent(renderer)
    lines = [  # the checkpoint gridlines and the freeze line run the full height
        Bbox.from_extents(x - 1, frame.y0, x + 1, frame.y1)
        for x, _ in (ax.transData.transform((day, 0.0))
                     for day in [*checkpoints, _day(ROUTER_FROZEN)])
    ]
    _timeline_labels(ax, style, [note.get_window_extent(renderer) for note in notes], marks,
                     lines)
    return _save(fig, out, style, slide)


def write_overview(
    final: FinalEvaluationReport, wide: PoolStudyReport, out_dir: Path, theme: Theme = LIGHT
) -> list[Path]:
    """The model landscape, routing mix and routing errors on the fresh prompts, and the
    provider-changes timeline."""
    fresh = _fresh_set(final.evaluations)
    models, left_out = _landscape(wide)
    if _fresh_set(wide.evaluations).prompts != fresh.prompts:
        raise ValueError("The wide study and the final evaluation used different fresh prompts")
    out_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams["svg.fonttype"] = "none"
    prompts = fresh.prompts
    plt.rcParams["svg.hashsalt"] = "final-model-landscape"
    gone = " and ".join(left_out)
    written = landscape_figure(
        models, _router_points(fresh), prompts,
        f"Every model and the router on the {prompts} fresh prompts",
        f"Billed cost for all {prompts} fresh prompts against right answers. Left out: {gone}, "
        "retired on Nov 12, which answered none of them.",
        out_dir / "final-model-landscape", theme,
    )
    plt.rcParams["svg.hashsalt"] = "final-routing-mix"
    rows, columns = _routing_mix(fresh)
    written += routing_mix_figure(
        rows, columns, prompts, f"Where each setting sends the {prompts} fresh prompts",
        f"Prompts sent to each model; every row adds up to {prompts}. Models are ordered by "
        "their own right answers. The oracle picks with hindsight, from what every model did.",
        out_dir / "final-routing-mix", theme,
    )
    plt.rcParams["svg.hashsalt"] = "final-routing-errors"
    written += routing_errors_figure(
        _routing_errors(fresh), prompts,
        "What the router got wrong at each priority, on the fresh prompts",
        f"{prompts} fresh prompts. Under-routed: wrong while a model the router expected to cost "
        "more was right. Over-routed: right while one it expected to cost less was also right.",
        out_dir / "final-routing-errors", theme,
    )
    plt.rcParams["svg.hashsalt"] = "provider-changes-timeline"
    written += timeline_figure(
        "Provider changes during the project",
        "Changes found on the providers, dated when they were found. The live catalog check, "
        "added after Mercury 3's retirement, found the last three.",
        out_dir / "provider-changes-timeline", theme,
    )
    return written


def write_all(
    out_dir: Path,
    theme: Theme = LIGHT,
    report_path: Path = REPORT_PATH,
    final_report_path: Path = FINAL_REPORT_PATH,
    scoring_fix_path: Path = SCORING_FIX_PATH,
    wide_study_path: Path = WIDE_STUDY_PATH,
) -> list[Path]:
    """Every figure this module draws, from the committed reports."""
    report = LearnedRouterReport.model_validate_json(report_path.read_text(encoding="utf-8"))
    held = report.heldout
    subtitle = (
        f"Held-out test split, read once. Router {held.artifact_id}, trained on "
        f"{' + '.join(held.trained_on)}; outcomes replayed from the saved matrix."
    )
    written = write_pair(
        held.strategies, held.prompts, subtitle, "held-out prompts", "cp3-heldout",
        out_dir, theme,
    )
    final = FinalEvaluationReport.model_validate_json(
        final_report_path.read_text(encoding="utf-8")
    )
    fix = ScoringFixReport.model_validate_json(scoring_fix_path.read_text(encoding="utf-8"))
    wide = PoolStudyReport.model_validate_json(wide_study_path.read_text(encoding="utf-8"))
    return written + write_robustness(final, out_dir, theme) + write_scoring_fix(
        fix, out_dir, theme
    ) + write_overview(final, wide, out_dir, theme)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    parser.add_argument("--final-report", type=Path, default=FINAL_REPORT_PATH)
    parser.add_argument("--scoring-fix-report", type=Path, default=SCORING_FIX_PATH)
    parser.add_argument("--wide-study", type=Path, default=WIDE_STUDY_PATH)
    parser.add_argument("--slides", type=Path, help="Write the dark slide versions here")
    args = parser.parse_args(argv)
    theme, out_dir = (SLIDE, args.slides) if args.slides else (LIGHT, FIGURE_DIR)
    for path in write_all(out_dir, theme, args.report, args.final_report,
                          args.scoring_fix_report, args.wide_study):
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
