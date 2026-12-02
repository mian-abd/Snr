import xml.etree.ElementTree as ElementTree
from pathlib import Path

import matplotlib.pyplot as plt
import pytest

from app.domain.models import EvaluationSet, FinalEvaluationReport, RobustnessReport
from app.domain.study import PoolStudyReport
from app.learned import plots

STEMS = {
    "cp3-heldout-accuracy-cost",
    "cp3-heldout-accuracy-latency",
    "final-robustness",
    "final-robustness-cost",
    "final-priority-sweep",
    "scoring-fix-robustness",
    "final-model-landscape",
    "final-routing-mix",
    "final-routing-errors",
    "provider-changes-timeline",
}


def _final_report() -> FinalEvaluationReport:
    return FinalEvaluationReport.model_validate_json(
        plots.FINAL_REPORT_PATH.read_text(encoding="utf-8")
    )


def _fresh_robustness() -> RobustnessReport:
    report = _final_report()
    return next(item for item in report.robustness if item.evaluation_id == "final")


def _fresh_evaluation() -> EvaluationSet:
    return plots._fresh_set(_final_report().evaluations)


def test_every_figure_renders_from_the_committed_reports(tmp_path: Path) -> None:
    for folder, theme in (("light", plots.LIGHT), ("slides", plots.SLIDE)):
        written = plots.write_all(tmp_path / folder, theme)
        assert {path.name for path in written} == {
            f"{stem}{suffix}" for stem in STEMS for suffix in (".png", ".svg")
        }
        for path in written:
            assert path.parent == tmp_path / folder
            if path.suffix == ".png":
                assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
            else:
                ElementTree.parse(path)  # well-formed SVG
        svg = (tmp_path / folder / "final-robustness.svg").read_text(encoding="utf-8")
        for title in ("Observed drift (Nov 12-13)", "Gemini 4 Argon fails 30% of calls",
                      "Router told about the change", "Same router, old estimates"):
            assert title in svg  # scenario titles and the legend are real text
        sweep = (tmp_path / folder / "final-priority-sweep.svg").read_text(encoding="utf-8")
        assert "w = 0.1" in sweep and "$0" in sweep
        landscape = (tmp_path / folder / "final-model-landscape.svg").read_text(encoding="utf-8")
        assert "Router · best quality" in landscape and "Kimi K3.1 Pro" in landscape
        if folder == "light":  # Mercury 3 has no point; only the subtitle names it
            assert "Left out: Mercury 3" in landscape
        else:
            assert "Mercury 3" not in landscape
        timeline = (tmp_path / folder / "provider-changes-timeline.svg").read_text(
            encoding="utf-8"
        )
        assert "Mercury 3 retired" in timeline and "Checkpoint 4" in timeline


def test_landscape_shows_every_model_that_answered() -> None:
    wide = PoolStudyReport.model_validate_json(
        plots.WIDE_STUDY_PATH.read_text(encoding="utf-8")
    )
    models, left_out = plots._landscape(wide)
    # 17 models on the fresh prompts; Mercury 3, retired, failed every call and is left out.
    assert len(models) == 16 and left_out == ["Mercury 3"]
    assert sum(model.added for model in models) == len(wide.added) == 8
    frozen = {model.model_id for model in models if not model.added}
    assert frozen == set(_fresh_evaluation().models) - {"mercury-3"}
    routers = {point.label: (point.accuracy, point.cost)
               for point in plots._router_points(_fresh_evaluation())}
    assert routers["Router · best quality"] == (282.0, pytest.approx(0.96392523))
    assert routers["Router · lowest cost"][0] == 265.0


def test_routing_mix_rows_send_every_fresh_prompt() -> None:
    fresh = _fresh_evaluation()
    rows, columns = plots._routing_mix(fresh)
    assert [sum(row.counts.values()) for row in rows] == [fresh.prompts] * 6 == [300] * 6
    assert "Router · fastest = balanced" in [row.label for row in rows]
    # Columns: the frozen pool's models some row uses, most right answers first.
    assert [column.correct for column in columns] == sorted(
        (column.correct for column in columns), reverse=True
    )
    assert columns[0].display_name == "Gemini 4 Argon" and len(columns) == 8
    assert "mercury-3" not in {column.model_id for column in columns}


def test_routing_error_parts_add_up_to_the_wrong_answers() -> None:
    rows = plots._routing_errors(_fresh_evaluation())
    assert [row.label for row in rows] == ["Lowest cost", "Best quality", "Fastest = balanced"]
    for row in rows:
        assert sum(row.parts) == row.wrong
    assert [row.parts for row in rows] == [(14, 19, 2), (14, 2, 2), (14, 8, 2)]
    assert [row.over_routed for row in rows] == [18, 276, 275]
    assert [plots._money(row.extra_cost_usd) for row in rows] == ["$0.0026", "$0.806", "$0.400"]


def test_timeline_has_the_five_provider_changes_in_its_span() -> None:
    start, end = plots.TIMELINE_SPAN
    dates = [when for when, _ in plots.PROVIDER_CHANGES]
    assert len(dates) == 5 and dates == sorted(dates)
    assert all(start <= when <= end for when in dates + [plots.ROUTER_FROZEN])
    fig, ax = plt.subplots(figsize=(13, 5.2))
    ax.set_xlim(0, (end - start).days)
    ax.set_ylim(-1, 1)
    fig.canvas.draw()
    overlaps = plots._timeline_labels(ax, plots.LIGHT, [], [], [])
    assert overlaps == [0.0] * 5  # every label found a clear spot
    plt.close(fig)


def test_text_inside_a_fill_follows_its_lightness() -> None:
    assert plots._inside_ink(plots.LIGHT.ramp[0]) == plots.INSIDE_DARK
    assert plots._inside_ink(plots.LIGHT.ramp[-1]) == plots.INSIDE_LIGHT
    assert plots._inside_ink(plots.SLIDE.ramp[-1]) == plots.INSIDE_DARK
    assert plots._inside_ink(plots.LIGHT.muted) == plots.INSIDE_LIGHT


def test_dumbbells_pair_the_told_router_with_its_old_estimates() -> None:
    fresh = _fresh_robustness()
    rows = plots._dumbbells(fresh, "latency", lambda item: float(item.correct))
    observed = [row for row in rows if row.observed]
    assert len(rows) == len(fresh.scenarios) and len(observed) == 1
    # Told that Mercury 3 was retired, the fastest setting routes around it; with its old
    # estimates it keeps sending prompts to the retired model.
    assert (observed[0].told, observed[0].old, observed[0].reference) == (276.0, 83.0, 284.0)
    assert plots._balanced_matches_fastest(fresh)


def test_free_cost_sits_left_of_the_cheapest_paid_value() -> None:
    fig, ax = plt.subplots()
    position = plots._cost_axis(ax, [0.0, 0.0034, 1.16], plots.LIGHT)
    assert position(0.0) == pytest.approx(1e-4) and position(0.0034) == 0.0034
    labels = [plots._dollars(tick) for tick in (1e-3, 0.01, 0.1, 1.0)]
    assert labels == ["$0.001", "$0.01", "$0.1", "$1"]
    plt.close(fig)
