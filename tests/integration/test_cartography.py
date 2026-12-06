"""Headless QGIS integration tests for M7 cartography, labeling, layout, and preview."""

import os
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from osgeo import gdal  # noqa: E402
import numpy as np  # noqa: E402

from qgis.testing import start_app  # noqa: E402
from qgis.testing.mocked import get_iface  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
)

APP = start_app()

from aigis.carto import register_cartography_tools  # noqa: E402
from aigis.tools.journal import TaskJournal  # noqa: E402
from aigis.tools.registry import ToolRegistry  # noqa: E402


class TestCartography(unittest.TestCase):
    """Verify vector/raster styling, labeling, Print Layout export, preview, and Undo."""

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.removeAllMapLayers()
        mgr = self.project.layoutManager()
        if mgr is not None:
            for lyt in list(mgr.printLayouts()):
                mgr.removeLayout(lyt)

        self.journal = TaskJournal()
        self.registry = ToolRegistry()
        register_cartography_tools(self.registry, get_iface(), self.journal)

        self.poly = QgsVectorLayer(
            "Polygon?crs=EPSG:32650&field=nama:string&field=kepadatan:double",
            "desa_kepadatan",
            "memory",
        )
        feats = []
        for i in range(6):
            f = QgsFeature(self.poly.fields())
            x0 = 500000 + i * 1000
            f.setGeometry(
                QgsGeometry.fromWkt(
                    f"POLYGON(({x0} 0, {x0 + 900} 0, {x0 + 900} 900, {x0} 900, {x0} 0))"
                )
            )
            f.setAttributes([f"Desa {i + 1}", float((i + 1) * 250)])
            feats.append(f)
        self.poly.dataProvider().addFeatures(feats)
        self.poly.updateExtents()
        self.project.addMapLayer(self.poly)

        self.tmpdir = tempfile.TemporaryDirectory()

    def tearDown(self):
        mgr = self.project.layoutManager()
        if mgr is not None:
            for lyt in list(mgr.printLayouts()):
                mgr.removeLayout(lyt)
        self.project.removeAllMapLayers()
        self.tmpdir.cleanup()

    def test_vector_styles_and_labels_undo(self):
        self.assertEqual(self.poly.renderer().type(), "singleSymbol")

        self.journal.begin_task("Graduated Jenks")
        res = self.registry.call(
            "set_graduated_style",
            {
                "layer": "desa_kepadatan",
                "field_or_expression": "kepadatan",
                "classes": 5,
                "method": "jenks",
                "ramp": "YlOrRd",
            },
        )
        self.assertEqual(res["classes"], 5)
        self.assertEqual(self.poly.renderer().type(), "graduatedSymbol")
        self.journal.undo_task()
        self.assertEqual(self.poly.renderer().type(), "singleSymbol")

        self.journal.begin_task("Categorized + Rule + Labels")
        self.registry.call(
            "set_categorized_style", {"layer": "desa_kepadatan", "field": "nama"}
        )
        self.assertEqual(self.poly.renderer().type(), "categorizedSymbol")

        self.registry.call(
            "set_rule_based_style",
            {
                "layer": "desa_kepadatan",
                "rules": [
                    {"label": "Padat", "expression": "kepadatan >= 1000", "color": "#ff0000"},
                    {"label": "Rendah", "expression": "kepadatan < 1000", "color": "#00ff00"},
                ],
            },
        )
        self.assertEqual(self.poly.renderer().type(), "RuleRenderer")

        self.registry.call(
            "set_labels",
            {"layer": "desa_kepadatan", "field_or_expression": "nama", "size": 9},
        )
        self.assertTrue(self.poly.labelsEnabled())

        count, errs = self.journal.undo_task()
        self.assertEqual(count, 3)
        self.assertEqual(errs, [])
        self.assertEqual(self.poly.renderer().type(), "singleSymbol")
        self.assertFalse(self.poly.labelsEnabled())

    def test_raster_pseudocolor_and_hillshade_undo(self):
        tif_path = os.path.join(self.tmpdir.name, "dem.tif")
        drv = gdal.GetDriverByName("GTiff")
        ds = drv.Create(tif_path, 16, 16, 1, gdal.GDT_Float32)
        ds.SetGeoTransform((500000.0, 30.0, 0.0, 1000.0, 0.0, -30.0))
        arr = np.arange(256, dtype=np.float32).reshape((16, 16))
        ds.GetRasterBand(1).WriteArray(arr)
        ds = None

        rlayer = QgsRasterLayer(tif_path, "dem_test")
        self.assertTrue(rlayer.isValid())
        self.project.addMapLayer(rlayer)

        self.journal.begin_task("Raster styles")
        self.registry.call(
            "set_raster_style",
            {"layer": "dem_test", "mode": "pseudocolor", "ramp": "Spectral"},
        )
        self.assertEqual(rlayer.renderer().type(), "singlebandpseudocolor")

        self.registry.call(
            "set_raster_style",
            {"layer": "dem_test", "mode": "hillshade"},
        )
        self.assertEqual(rlayer.renderer().type(), "hillshade")

        count, errs = self.journal.undo_task()
        self.assertEqual(count, 2)
        self.assertEqual(errs, [])
        self.assertEqual(rlayer.renderer().type(), "singlebandgray")

    def test_m7_demo_thematic_map_a3_pdf_png_preview_and_undo(self):
        self.journal.begin_task("Peta Tematik Kepadatan A3")
        self.registry.call(
            "set_graduated_style",
            {
                "layer": "desa_kepadatan",
                "field_or_expression": "kepadatan",
                "classes": 5,
                "method": "quantile",
            },
        )
        self.registry.call(
            "set_labels",
            {"layer": "desa_kepadatan", "field_or_expression": "nama"},
        )
        lyt_res = self.registry.call(
            "create_print_layout",
            {
                "name": "Peta_Kepadatan",
                "title": "Peta Kepadatan Penduduk",
                "paper": "A3",
                "orientation": "landscape",
                "extent": "desa_kepadatan",
                "source_text": "Sumber: AIGIS Test",
            },
        )
        self.assertEqual(lyt_res["width_mm"], 420.0)
        self.assertEqual(lyt_res["height_mm"], 297.0)

        pdf_path = os.path.join(self.tmpdir.name, "peta_kepadatan.pdf")
        png_path = os.path.join(self.tmpdir.name, "peta_kepadatan.png")
        pdf_res = self.registry.call(
            "export_layout",
            {"name": "Peta_Kepadatan", "format": "pdf", "path": pdf_path, "dpi": 100},
        )
        png_res = self.registry.call(
            "export_layout",
            {"name": "Peta_Kepadatan", "format": "png", "path": png_path, "dpi": 100},
        )
        self.assertGreater(pdf_res["size_bytes"], 0)
        self.assertGreater(png_res["size_bytes"], 0)

        prev_res = self.registry.call(
            "render_map_preview", {"width": 400, "height": 300, "extent": "desa_kepadatan"}
        )
        self.assertTrue(os.path.isfile(prev_res["preview_path"]))
        self.assertTrue(len(prev_res["_image_png_base64"]) > 100)

        count, errs = self.journal.undo_task()
        self.assertEqual(count, 5)
        self.assertEqual(errs, [])
        self.assertEqual(self.registry.call("list_layouts", {})["count"], 0)
        self.assertFalse(os.path.exists(pdf_path))
        self.assertFalse(os.path.exists(png_path))
        self.assertEqual(self.poly.renderer().type(), "singleSymbol")


if __name__ == "__main__":
    unittest.main()
