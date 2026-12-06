"""Generate sample GeoPackage and CSV data for M6 testing inside sample_data/."""

import csv
import os

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransformContext,
    QgsFeature,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QMetaType


def main() -> None:
    app = QgsApplication([], False)
    app.initQgis()

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_dir = os.path.join(repo_root, "sample_data")
    os.makedirs(out_dir, exist_ok=True)

    gpkg_path = os.path.join(out_dir, "desa_sample.gpkg")
    csv_path = os.path.join(out_dir, "penduduk_sample.csv")

    mem = QgsVectorLayer("Polygon?crs=EPSG:32650", "desa", "memory")
    dp = mem.dataProvider()
    dp.addAttributes(
        [
            QgsField("kode_desa", QMetaType.Type.QString),
            QgsField("nama_desa", QMetaType.Type.QString),
            QgsField("kecamatan", QMetaType.Type.QString),
            QgsField("luas_ha", QMetaType.Type.Double),
            QgsField("status", QMetaType.Type.QString),
        ]
    )
    mem.updateFields()

    rows = [
        ("6504010001", "Tideng Pale", "Sesayap", 412.5, "aktif"),
        ("6504010002", "Tideng Pale Timur", "Sesayap", 358.2, "aktif"),
        ("6504010003", "Sebidai", "Sesayap", 620.0, "aktif"),
        ("6504010004", "Gunawan", "Sesayap", 510.4, "perlu_verifikasi"),
        ("6504010005", "Limbu Sedulun", "Sesayap", 480.8, "aktif"),
    ]

    base_x = 560000.0
    base_y = 408000.0
    feats = []
    for idx, (kode, nama, kec, luas, status) in enumerate(rows):
        x0 = base_x + idx * 1200.0
        y0 = base_y + (idx % 2) * 1000.0
        ring = [
            QgsPointXY(x0, y0),
            QgsPointXY(x0 + 1000.0, y0),
            QgsPointXY(x0 + 1000.0, y0 + 800.0),
            QgsPointXY(x0, y0 + 800.0),
            QgsPointXY(x0, y0),
        ]
        f = QgsFeature(mem.fields())
        f.setGeometry(QgsGeometry.fromPolygonXY([ring]))
        f.setAttributes([kode, nama, kec, luas, status])
        feats.append(f)

    dp.addFeatures(feats)
    mem.updateExtents()

    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = "GPKG"
    opts.layerName = "desa"
    opts.actionOnExistingFile = (
        QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile
    )
    err, err_msg, _fn, _lyr = QgsVectorFileWriter.writeAsVectorFormatV3(
        mem, gpkg_path, QgsCoordinateTransformContext(), opts
    )
    if err != QgsVectorFileWriter.WriterError.NoError:
        raise RuntimeError(f"Failed to write GPKG: {err_msg}")

    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["kode_desa", "jumlah_penduduk", "jumlah_kk", "tahun"])
        writer.writerow(["6504010001", 4820, 1210, 2025])
        writer.writerow(["6504010002", 3150, 805, 2025])
        writer.writerow(["6504010003", 1940, 490, 2025])
        writer.writerow(["6504010004", 2680, 670, 2025])
        writer.writerow(["6504010005", 2110, 530, 2025])

    print(f"Created: {gpkg_path}")
    print(f"Created: {csv_path}")
    app.exitQgis()


if __name__ == "__main__":
    main()
