"""Headless QGIS integration tests for core mutation tools and TaskJournal undo."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.testing import start_app  # noqa: E402
from qgis.testing.mocked import get_iface  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsCoordinateReferenceSystem,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)

APP = start_app()

from aigis.tools.core_mutate import register_core_mutate_tools  # noqa: E402
from aigis.tools.core_read import register_core_read_tools  # noqa: E402
from aigis.tools.journal import TaskJournal  # noqa: E402
from aigis.tools.registry import ToolRegistry  # noqa: E402


class TestCoreMutateTools(unittest.TestCase):
    """Verify mutation tools and 1-click LIFO Undo restoration."""

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.removeAllMapLayers()
        self.project.setCrs(QgsCoordinateReferenceSystem("EPSG:4326"))
        self.journal = TaskJournal()
        self.registry = ToolRegistry()
        iface = get_iface()
        register_core_read_tools(self.registry, iface)
        register_core_mutate_tools(self.registry, iface, self.journal)

    def tearDown(self):
        self.project.removeAllMapLayers()

    def test_create_scratch_layer_and_undo(self):
        self.journal.begin_task("Create scratch")
        res = self.registry.call(
            "create_scratch_layer",
            {
                "name": "temp_lines",
                "geometry_type": "LineString",
                "crs": "EPSG:32650",
                "fields": [{"name": "nama", "type": "string"}],
            },
        )
        self.assertEqual(res["crs"], "EPSG:32650")
        self.assertEqual(len(self.project.mapLayersByName("temp_lines")), 1)

        count, errors = self.journal.undo_task()
        self.assertEqual(count, 1)
        self.assertEqual(errors, [])
        self.assertEqual(len(self.project.mapLayersByName("temp_lines")), 0)

    def test_rename_visibility_crs_and_select_undo(self):
        layer = QgsVectorLayer(
            "Point?crs=EPSG:4326&field=pop:integer", "pts", "memory"
        )
        f1 = QgsFeature(layer.fields())
        f1.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(106.8, -6.2)))
        f1.setAttributes([100])
        f2 = QgsFeature(layer.fields())
        f2.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(107.0, -6.5)))
        f2.setAttributes([500])
        layer.dataProvider().addFeatures([f1, f2])
        self.project.addMapLayer(layer)

        self.journal.begin_task("Multi props")
        self.registry.call("rename_layer", {"layer": "pts", "new_name": "pts2"})
        self.registry.call(
            "set_layer_visibility", {"layer": "pts2", "visible": False}
        )
        self.registry.call("set_project_crs", {"crs": "EPSG:3857"})
        self.registry.call(
            "select_features", {"layer": "pts2", "expression": "pop > 200"}
        )

        self.assertEqual(layer.name(), "pts2")
        self.assertEqual(self.project.crs().authid(), "EPSG:3857")
        self.assertEqual(layer.selectedFeatureCount(), 1)

        count, errors = self.journal.undo_task()
        self.assertEqual(count, 4)
        self.assertEqual(errors, [])
        self.assertEqual(layer.name(), "pts")
        self.assertEqual(self.project.crs().authid(), "EPSG:4326")
        self.assertEqual(layer.selectedFeatureCount(), 0)
        node = self.project.layerTreeRoot().findLayer(layer.id())
        self.assertTrue(node.isVisible())

    def test_field_add_calc_update_delete_and_undo(self):
        layer = QgsVectorLayer(
            "Point?crs=EPSG:4326&field=pop:integer", "kota", "memory"
        )
        f1 = QgsFeature(layer.fields())
        f1.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(106.8, -6.2)))
        f1.setAttributes([10])
        layer.dataProvider().addFeatures([f1])
        self.project.addMapLayer(layer)

        self.journal.begin_task("Fields")
        self.registry.call(
            "add_field",
            {"layer": "kota", "field_name": "label", "field_type": "string"},
        )
        self.registry.call(
            "calculate_field",
            {"layer": "kota", "field_name": "double_pop", "expression": "pop * 2"},
        )
        fid = next(layer.getFeatures()).id()
        self.registry.call(
            "update_attributes",
            {
                "layer": "kota",
                "updates": [{"feature_id": fid, "attributes": {"label": "A"}}],
            },
        )
        feat = layer.getFeature(fid)
        self.assertEqual(feat["double_pop"], 20.0)
        self.assertEqual(feat["label"], "A")

        self.registry.call(
            "delete_field", {"layer": "kota", "field_name": "label"}
        )
        self.assertEqual(layer.fields().indexFromName("label"), -1)

        count, errors = self.journal.undo_task()
        self.assertEqual(count, 4)
        self.assertEqual(errors, [])
        self.assertEqual(layer.fields().indexFromName("label"), -1)
        self.assertEqual(layer.fields().indexFromName("double_pop"), -1)

    def test_m2_demo_remove_layer_x_and_calculate_area_on_y_then_undo(self):
        layer_x = QgsVectorLayer(
            "Point?crs=EPSG:4326&field=name:string", "layer_x", "memory"
        )
        fx = QgsFeature(layer_x.fields())
        fx.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(117.0, -0.5)))
        fx.setAttributes(["Titik X"])
        layer_x.dataProvider().addFeatures([fx])

        layer_y = QgsVectorLayer(
            "Polygon?crs=EPSG:32650&field=name:string", "layer_y", "memory"
        )
        fy = QgsFeature(layer_y.fields())
        fy.setGeometry(
            QgsGeometry.fromWkt(
                "POLYGON((500000 0, 500100 0, 500100 100, 500000 100, 500000 0))"
            )
        )
        fy.setAttributes(["Blok Y"])
        layer_y.dataProvider().addFeatures([fy])

        self.project.addMapLayer(layer_x)
        self.project.addMapLayer(layer_y)

        self.journal.begin_task("Hapus X lalu tambah field luas di Y")
        self.registry.call("remove_layer", {"layer": "layer_x"})
        self.registry.call(
            "calculate_field",
            {
                "layer": "layer_y",
                "field_name": "luas",
                "expression": "$area",
                "field_type": "double",
            },
        )

        self.assertEqual(len(self.project.mapLayersByName("layer_x")), 0)
        y_feat = next(self.project.mapLayersByName("layer_y")[0].getFeatures())
        self.assertAlmostEqual(float(y_feat["luas"]), 10000.0, delta=1.0)

        count, errors = self.journal.undo_task()
        self.assertEqual(count, 2)
        self.assertEqual(errors, [])

        restored_x_list = self.project.mapLayersByName("layer_x")
        self.assertEqual(len(restored_x_list), 1)
        self.assertEqual(restored_x_list[0].featureCount(), 1)
        self.assertEqual(next(restored_x_list[0].getFeatures())["name"], "Titik X")
        self.assertEqual(layer_y.fields().indexFromName("luas"), -1)


if __name__ == "__main__":
    unittest.main()
