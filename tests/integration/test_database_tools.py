"""Headless QGIS integration tests for M6 database, SQL, Virtual Layer, and Join tools."""

import os
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from qgis.testing import start_app  # noqa: E402
from qgis.testing.mocked import get_iface  # noqa: E402
from qgis.core import (  # noqa: E402
    QgsCoordinateTransformContext,
    QgsFeature,
    QgsGeometry,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
)

APP = start_app()

from aigis.db import register_database_tools  # noqa: E402
from aigis.tools.journal import TaskJournal  # noqa: E402
from aigis.tools.registry import ToolRegistry  # noqa: E402


class TestDatabaseTools(unittest.TestCase):
    """Verify GeoPackage SQL read/write + Undo, Virtual Layer, and Table Join."""

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.removeAllMapLayers()
        self.journal = TaskJournal()
        self.registry = ToolRegistry()
        register_database_tools(self.registry, get_iface(), self.journal)

        self.tmpdir = tempfile.TemporaryDirectory()
        self.gpkg_path = os.path.join(self.tmpdir.name, "test_db.gpkg")

        mem = QgsVectorLayer(
            "Polygon?crs=EPSG:32650&field=nama:string&field=penduduk:integer&field=luas_km2:double",
            "desa",
            "memory",
        )
        f1 = QgsFeature(mem.fields())
        f1.setGeometry(
            QgsGeometry.fromWkt("POLYGON((500000 0, 501000 0, 501000 1000, 500000 1000, 500000 0))")
        )
        f1.setAttributes(["Desa A", 5000, 1.0])
        f2 = QgsFeature(mem.fields())
        f2.setGeometry(
            QgsGeometry.fromWkt("POLYGON((501000 0, 502000 0, 502000 1000, 501000 1000, 501000 0))")
        )
        f2.setAttributes(["Desa B", 500, 2.0])
        mem.dataProvider().addFeatures([f1, f2])

        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "GPKG"
        opts.layerName = "desa"
        err, msg, _fn, _ln = QgsVectorFileWriter.writeAsVectorFormatV3(
            mem, self.gpkg_path, QgsCoordinateTransformContext(), opts
        )
        self.assertEqual(err, QgsVectorFileWriter.WriterError.NoError, msg)

    def tearDown(self):
        self.project.removeAllMapLayers()
        self.tmpdir.cleanup()

    def test_gpkg_list_query_write_and_undo(self):
        tables = self.registry.call(
            "list_db_tables", {"database_path": self.gpkg_path}
        )
        t_names = [t["table_name"] for t in tables["tables"]]
        self.assertIn("desa", t_names)

        q_res = self.registry.call(
            "query_sql",
            {
                "database_path": self.gpkg_path,
                "sql": "SELECT nama, penduduk / luas_km2 AS kepadatan FROM desa WHERE penduduk / luas_km2 > 1000",
            },
        )
        self.assertEqual(q_res["row_count"], 1)
        self.assertEqual(q_res["rows"][0][0], "Desa A")

        self.journal.begin_task("SQL Update + Create")
        u_res = self.registry.call(
            "execute_sql_write",
            {
                "database_path": self.gpkg_path,
                "sql": "UPDATE desa SET penduduk = 9999 WHERE nama = 'Desa B'",
            },
        )
        self.assertTrue(u_res["undo_available"])

        c_res = self.registry.call(
            "execute_sql_write",
            {
                "database_path": self.gpkg_path,
                "sql": "CREATE TABLE ringkasan (kode TEXT)",
            },
        )
        self.assertTrue(c_res["undo_available"])

        # Verify update took effect
        check = self.registry.call(
            "query_sql",
            {
                "database_path": self.gpkg_path,
                "sql": "SELECT penduduk FROM desa WHERE nama = 'Desa B'",
            },
        )
        self.assertEqual(check["rows"][0][0], 9999)

        # Undo restores penduduk=500 and drops ringkasan
        count, errs = self.journal.undo_task()
        self.assertEqual(count, 2)
        self.assertEqual(errs, [])

        check_after = self.registry.call(
            "query_sql",
            {
                "database_path": self.gpkg_path,
                "sql": "SELECT penduduk FROM desa WHERE nama = 'Desa B'",
            },
        )
        self.assertEqual(check_after["rows"][0][0], 500)
        tables_after = self.registry.call(
            "list_db_tables", {"database_path": self.gpkg_path}
        )
        self.assertNotIn("ringkasan", [t["table_name"] for t in tables_after["tables"]])

    def test_join_attributes_and_virtual_layer(self):
        poly = QgsVectorLayer(
            "Polygon?crs=EPSG:4326&field=kode:string", "desa_poly", "memory"
        )
        fp = QgsFeature(poly.fields())
        fp.setGeometry(QgsGeometry.fromWkt("POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))"))
        fp.setAttributes(["D01"])
        poly.dataProvider().addFeatures([fp])

        csv_tbl = QgsVectorLayer(
            "NoGeometry?field=kode:string&field=jumlah:integer",
            "data_penduduk",
            "memory",
        )
        ft = QgsFeature(csv_tbl.fields())
        ft.setAttributes(["D01", 1234])
        csv_tbl.dataProvider().addFeatures([ft])

        self.project.addMapLayer(poly)
        self.project.addMapLayer(csv_tbl)

        self.journal.begin_task("Join + Virtual")
        j_res = self.registry.call(
            "join_attributes",
            {
                "target_layer": "desa_poly",
                "join_layer": "data_penduduk",
                "target_field": "kode",
                "join_field": "kode",
            },
        )
        self.assertIn("data_penduduk_jumlah", j_res["joined_fields"])

        v_res = self.registry.call(
            "virtual_layer_query",
            {
                "sql": "SELECT * FROM desa_poly",
                "layer_name": "v_desa",
            },
        )
        self.assertEqual(v_res["feature_count"], 1)

        count, errs = self.journal.undo_task()
        self.assertEqual(count, 2)
        self.assertEqual(errs, [])
        self.assertEqual(len(self.project.mapLayersByName("v_desa")), 0)
        self.assertEqual([f.name() for f in poly.fields()], ["kode"])


if __name__ == "__main__":
    unittest.main()
