import re
import xml.etree.ElementTree as ET

from anyeval.compare import compare_arms, main
from anyeval.report_html import render_html
from test_compare import job, meter, score


def two_arms(tmp_path):
    plain = job(tmp_path, "plain", {"a1": "pass-mock", "a2": "fail-wrong-output"}, task_of={"a1": "t1", "a2": "t2"})
    bm = job(tmp_path, "bm", {"b1": "pass-mock", "b2": "pass-mock"}, task_of={"b1": "t1", "b2": "t2"})
    meter(plain / "a1", orchestrator_cost=0.01, run_totals=[0.02])
    meter(bm / "b1", orchestrator_cost=0.01, run_totals=[0.08])
    return [plain, bm]


def svg(page: str, chart: str) -> ET.Element:
    found = re.search(rf'<svg[^>]*id="{chart}".*?</svg>', page, re.S)
    assert found, f"no svg {chart}"
    return ET.fromstring(found.group(0))


def test_scatter_plots_one_labelled_point_per_arm_cheaper_to_the_left(tmp_path):
    chart = svg(render_html(compare_arms(two_arms(tmp_path))), "scatter")
    points = {c.find("title").text.split(":")[0]: c for c in chart.iter("circle")}
    labels = [t.text for t in chart.iter("text")]

    assert set(points) == {"plain", "bm"}
    assert "plain" in labels and "bm" in labels
    assert float(points["plain"].get("cx")) < float(points["bm"].get("cx"))  # $0.02 vs $0.08
    assert float(points["plain"].get("cy")) > float(points["bm"].get("cy"))  # 50% sits below 100%


def test_scatter_names_the_arms_it_cannot_plot(tmp_path):
    free = job(tmp_path, "free", {"a": "pass-mock"})  # the mock model reports no cost

    page = render_html(compare_arms([free]))

    assert "Not plotted (no pass rate or no cost): free" in page
    assert not list(svg(page, "scatter").iter("circle"))


def test_grid_has_a_coloured_cell_per_task_and_arm(tmp_path):
    chart = svg(render_html(compare_arms(two_arms(tmp_path))), "grid")
    cells = [(r.find("title").text, r.get("class")) for r in chart.iter("rect")]

    assert ("t1, plain: 1/1", "cell s4") in cells
    assert ("t2, plain: 0/1", "cell s0") in cells
    assert ("t2, bm: 1/1", "cell s4") in cells
    assert len(cells) == 4


def test_grid_greys_a_cell_with_nothing_graded(tmp_path):
    broken = job(tmp_path, "broken", {"a": "agent-timeout"}, task_of={"a": "t1"})
    cell = next(svg(render_html(compare_arms([broken])), "grid").iter("rect"))
    assert cell.get("class") == "cell none"


def test_page_keeps_the_tables_below_the_charts_and_stands_alone(tmp_path):
    arms = two_arms(tmp_path)
    score(arms[0] / "a1", files={"job.txt": "1"})

    page = render_html(compare_arms(arms))

    assert page.index('id="grid"') < page.index("<table")
    assert page.count("<table") == 4  # arms, tasks, scores by arm, scores by task
    assert "prefers-color-scheme: dark" in page
    assert not re.search(r'(src|href)="', page) and "<script" not in page


def test_names_from_folders_and_tasks_are_escaped(tmp_path):
    arm = job(tmp_path, "a<b", {"a": "pass-mock"}, task_of={"a": "x & <y>"})
    meter(arm / "a", orchestrator_cost=0.01, run_totals=[0.01])

    page = render_html(compare_arms([arm]))

    assert "a&lt;b" in page and "x &amp; &lt;y&gt;" in page
    assert "<y>" not in page


def test_main_writes_the_page_and_still_prints_the_tables(tmp_path, capsys):
    out = tmp_path / "report.html"
    plain, bm = two_arms(tmp_path)

    assert main([str(plain), str(bm), "--html", str(out)]) == 0

    assert 'id="scatter"' in out.read_text()
    assert "| plain |" in capsys.readouterr().out


def test_scatter_labels_cover_neither_a_point_nor_another_label(tmp_path):
    arms = []
    for name, cost in [("main-plain-model", 0.06), ("main-plain-other", 0.17), ("main-bm-model", 0.6)]:
        arm = job(tmp_path, name, {"a": "pass-mock"})
        meter(arm / "a", orchestrator_cost=cost, run_totals=[cost])
        arms.append(arm)

    chart = svg(render_html(compare_arms(arms)), "scatter")

    boxes = []
    for label in (t for t in chart.iter("text") if t.text.startswith("main-")):
        x, y, width = float(label.get("x")), float(label.get("y")), 7.2 * len(label.text)
        left = x - {"start": 0, "middle": width / 2, "end": width}[label.get("text-anchor")]
        boxes.append((left, y - 10, left + width, y + 2))
    for c in chart.iter("circle"):
        x, y = float(c.get("cx")), float(c.get("cy"))
        boxes.append((x - 6, y - 6, x + 6, y + 6))
    overlaps = [
        (a, b)
        for i, a in enumerate(boxes)
        for b in boxes[i + 1 :]
        if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
    ]
    assert len(boxes) == 6 and not overlaps
