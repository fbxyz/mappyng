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
    def test_legend_zero_swatch_before_the_first_class(
            self, gdf, orientation, label_position):
        _, svg = _render(gdf, num_classes=4, legend={
            "orientation": orientation, "label_position": label_position,
            "zero_label": "None", "nodata_label": "No data"})
        rects = _legend(svg)
        zero = rects["choropleth-legend-zero"]
        assert zero.get("fill") == ZERO
        texts = [t.text for t in svg.iter(SVG + "text")]
        assert "None" in texts and "No data" in texts
        # One more swatch at the start of the classes. In a vertical
        # "border" legend, a little room keeps the labels apart.
        key = "x" if orientation == "horizontal" else "y"
        pos = [float(rects[k].get(key)) for k in (
            "choropleth-legend-zero", "choropleth-legend-swatch-0",
            "choropleth-legend-swatch-1")]
        assert pos[0] < pos[1] < pos[2]
        if orientation == "horizontal" or label_position == "center":
            assert pos[1] - pos[0] == pytest.approx(pos[2] - pos[1])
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
        assert "0" in [t.text for t in svg.iter(SVG + "text")]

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
