"""Tests for ``Choropleth(zero_class=True)``: zeros set apart from the classes."""

import xml.etree.ElementTree as ET

import numpy as np
import pytest

from mappyng import Inset, Insets, Map, Zoom
from mappyng.layers import Choropleth

SVG = "{http://www.w3.org/2000/svg}"
BBOX = [90000, 6040000, 1280000, 7150000]
PARIS = [600000, 6820000, 700000, 6900000]
CORSE = [1150000, 6040000, 1250000, 6200000]
ZERO = "#ffffff"


@pytest.fixture
def gdf(gdf_departments):
    """Departments with a rate, a third of them at exactly 0, one missing."""
    g = gdf_departments.copy()
    g["v"] = np.linspace(1.0, 50.0, len(g))
    g.loc[g.index[::3], "v"] = 0.0
    g.loc[g.index[1], "v"] = np.nan
    g.loc[g.index[2], "v"] = 1e-9          # close to 0, not a zero
    return g


def _render(gdf, *, zoom=False, insets=False, **kwargs):
    m = Map(gdf, bbox=BBOX, width=900, height=800)
    if zoom:
        m.add(Zoom(PARIS, x=560, y=80, width=300, height=240))
    if insets:
        m.add(Insets([Inset("Corse", bbox=CORSE, crs=2154)], spacing=10))
    layer = Choropleth(gdf, column="v", zero_class=True, **kwargs)
    m.add(layer)
    return layer, ET.fromstring(m.to_string())


def _paths(svg):
    return [p for p in svg.iter(SVG + "path")
            if (p.get("id") or "").startswith("choro-")
            and "nodata" not in p.get("id")]


def _row(path):
    return path.get("id").rsplit("-", 1)[1]


def _legend(svg):
    return {r.get("id"): r for r in svg.iter(SVG + "rect")
            if (r.get("id") or "").startswith("choropleth-legend")}


class TestZeroClass:

    def test_zeros_out_of_the_classes(self, gdf):
        layer, svg = _render(gdf, method="Quantiles", num_classes=4)
        report = layer.report
        nonzero = gdf["v"].dropna()
        nonzero = nonzero[nonzero != 0]
        assert report.n_zero == int((gdf["v"] == 0).sum())
        assert report.n_valid == len(nonzero)
        assert report.bins[0] == pytest.approx(nonzero.min(), abs=0.1)
        assert len(report.colors) == 4

    def test_zeros_drawn_in_zero_color_with_their_css_class(self, gdf):
        _, svg = _render(gdf, zero_color="#eeeeee")
        zero_rows = {str(i) for i in gdf.index[gdf["v"] == 0]}
        for p in _paths(svg):
            if _row(p) in zero_rows:
                assert p.get("fill") == "#eeeeee"
                assert p.get("class") == "choropleth choropleth-zero"
                assert p.get("data-value") is not None
            else:
                assert p.get("fill") != "#eeeeee"
                assert "choropleth-zero" not in p.get("class")

    def test_only_an_exact_zero_counts(self, gdf):
        _, svg = _render(gdf)
        near = str(gdf.index[2])
        path = next(p for p in _paths(svg) if _row(p) == near)
        assert path.get("class") == "choropleth choropleth-0"

    def test_explicit_colours_and_breaks_on_the_non_zero_values(self, gdf):
        colors = ["#fee5d9", "#fcae91", "#fb6a4a", "#cb181d"]
        layer, svg = _render(gdf, cmap=colors, method=[1e-9, 10, 20, 30, 50])
        assert layer.report.colors == colors
        assert layer.report.counts and sum(layer.report.counts) == layer.report.n_valid
        fills = {p.get("fill") for p in _paths(svg)}
        assert fills == set(colors) | {ZERO}

    def test_zoom_and_insets_keep_the_zero_color(self, gdf):
        _, svg = _render(gdf, zoom=True, insets=True, simplify="auto")
        zero_rows = {str(i) for i in gdf.index[gdf["v"] == 0]}
        zero_paths = [p for p in _paths(svg) if _row(p) in zero_rows]
        # Paris departments in the zoom and Corsica in the inset are drawn
        # a second time: more zero paths than zero departments on the map.
        assert len(zero_paths) > 0
        assert {p.get("fill") for p in zero_paths} == {ZERO}

    def test_dissolve_merges_the_zeros_into_one_class(self, gdf):
        _, svg = _render(gdf, dissolve=True)
        zero = [p for p in _paths(svg) if "choropleth-zero" in p.get("class")]
        assert zero and {p.get("fill") for p in zero} == {ZERO}

    @pytest.mark.parametrize("orientation", ["horizontal", "vertical"])
    @pytest.mark.parametrize("label_position", ["border", "center"])
    def test_legend_zero_class_first_and_set_apart(
            self, gdf, orientation, label_position):
        _, svg = _render(gdf, num_classes=4, legend={
            "orientation": orientation, "label_position": label_position,
            "zero_label": "None", "nodata_label": "No data"})
        rects = _legend(svg)
        zero = rects["choropleth-legend-zero"]
        assert zero.get("fill") == ZERO
        texts = [t.text for t in svg.iter(SVG + "text")]
        assert "No data" in texts
        if label_position == "center":
            assert "None" in texts
        else:
            # A class from 0 to 0: both bounds are 0.
            # (The third "0.0" is the lower bound of the first class, 1e-9.)
            assert texts.count("0.0") >= 2 and "None" not in texts
        # First, and set apart: more room before the first class than
        # between two classes.
        key = "x" if orientation == "horizontal" else "y"
        pos = [float(rects[k].get(key)) for k in (
            "choropleth-legend-zero", "choropleth-legend-swatch-0",
            "choropleth-legend-swatch-1")]
        assert pos[0] < pos[1] < pos[2]
        assert pos[1] - pos[0] > pos[2] - pos[1]
        other = "y" if key == "x" else "x"
        assert (zero.get(other)
                == rects["choropleth-legend-swatch-0"].get(other))

    def test_horizontal_nodata_right_after_the_classes(self, gdf):
        _, svg = _render(gdf, num_classes=4)
        rects = _legend(svg)
        assert (float(rects["choropleth-legend-swatch-3"].get("x"))
                < float(rects["choropleth-legend-nodata"].get("x")))

    def test_vertical_legend_below(self, gdf):
        _, svg = _render(gdf, num_classes=4, legend={
            "orientation": "vertical", "nodata_position": "below"})
        rects = _legend(svg)
        ys = [float(rects[k].get("y")) for k in (
            "choropleth-legend-zero", "choropleth-legend-swatch-0",
            "choropleth-legend-swatch-3", "choropleth-legend-nodata")]
        assert ys == sorted(ys)

    def test_no_zero_swatch_without_zeros(self, gdf):
        g = gdf[gdf["v"] != 0]
        _, svg = _render(g)
        assert "choropleth-legend-zero" not in _legend(svg)

    def test_histogram_leaves_the_zeros_out(self, gdf, monkeypatch):
        import mappyng.choropleth_legend as cl
        seen = {}
        original = cl._draw_legend_histogram

        def spy(legend_g, x, y, values, *args, **kwargs):
            seen["values"] = values
            return original(legend_g, x, y, values, *args, **kwargs)

        monkeypatch.setattr(cl, "_draw_legend_histogram", spy)
        layer, _ = _render(gdf, legend={"histogram": True})
        # Only the classified values: the 1e-9 one (shown as 0.0 once
        # rounded) is one of them, the exact zeros are not.
        assert len(seen["values"]) == layer.report.n_valid

    def test_only_zeros_raises(self, gdf):
        g = gdf.copy()
        g["v"] = 0.0
        with pytest.raises(ValueError, match="only zeros"):
            _render(g)

    def test_off_by_default(self, gdf):
        m = Map(gdf, bbox=BBOX, width=900, height=800)
        layer = Choropleth(gdf, column="v")
        m.add(layer)
        svg = ET.fromstring(m.to_string())
        assert layer.report.n_zero == 0
        assert "choropleth-legend-zero" not in _legend(svg)


class TestRotatedLabels:
    """Turned legend labels sit centred under their boundary."""

    @pytest.mark.parametrize("text", ["0", "12.5", "1 312.01", "123 456.789"])
    @pytest.mark.parametrize("angle", [-33.0, -60.0, 45.0])
    def test_centre_under_x_and_top_on_top(self, text, angle):
        from mappyng.choropleth_legend import _add_rotated_label
        g = ET.Element("g")
        x0, y0, x1, _ = _add_rotated_label(
            g, 100.0, 50.0, text, angle, "middle", 12.0, "sans", "#000")
        assert (x0 + x1) / 2 == pytest.approx(100.0, abs=0.01)
        assert y0 == pytest.approx(50.0)
        el = g.find("text")
        assert el.get("text-anchor") == "middle"
        assert f"rotate({angle}" in el.get("transform")

    def test_end_anchor_puts_the_end_under_x(self):
        from mappyng.choropleth_legend import _add_rotated_label
        g = ET.Element("g")
        _add_rotated_label(g, 100.0, 50.0, "1 312.01", -33.0, "end",
                           12.0, "sans", "#000")
        el = g.find("text")
        # The end of the text is on x, half a digit height above the
        # baseline: the anchor is a little to the side.
        assert abs(float(el.get("x")) - 100.0) < 12.0

    def test_horizontal_labels_centred_on_the_junctions(self, gdf):
        _, svg = _render(gdf, num_classes=4, legend={
            "orientation": "horizontal", "decimals": 2})
        rects = _legend(svg)
        s0 = rects["choropleth-legend-swatch-0"]
        s1 = rects["choropleth-legend-swatch-1"]
        junction = (float(s0.get("x")) + float(s0.get("width"))
                    + float(s1.get("x"))) / 2
        from mappyng.choropleth_legend import _DIGIT_HEIGHT
        texts = [t for t in svg.iter(SVG + "text")
                 if "rotate" in (t.get("transform") or "")]
        # The label of the junction is the 4th one (0, 0, min, then it).
        t = texts[3]
        fs = float(t.get("font-size"))
        ang = np.radians(float(t.get("transform").split("(")[1].split(",")[0]))
        h = _DIGIT_HEIGHT * fs
        cx = float(t.get("x")) + (h / 2) * np.sin(ang)
        assert cx == pytest.approx(junction, abs=0.01)
