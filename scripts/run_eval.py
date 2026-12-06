"""Offline & live evaluation harness for AIGIS scenarios (M1-M9)."""

import argparse
import os
from pathlib import Path
import sys
import time
import yaml

REPO_ROOT = str(Path(__file__).resolve().parents[1])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)


def _setup_fixture(name: str, project) -> None:
    from qgis.core import QgsFeature, QgsGeometry, QgsVectorLayer

    project.removeAllMapLayers()
    mgr = project.layoutManager()
    if mgr is not None:
        for lyt in list(mgr.printLayouts()):
            mgr.removeLayout(lyt)

    if name in ("vector_line", "vector_both"):
        line = QgsVectorLayer(
            "LineString?crs=EPSG:32650&field=nama:string", "sungai_eval", "memory"
        )
        f = QgsFeature(line.fields())
        f.setGeometry(QgsGeometry.fromWkt("LINESTRING(500000 0, 502000 0)"))
        f.setAttributes(["Sungai Eval"])
        line.dataProvider().addFeatures([f])
        line.updateExtents()
        project.addMapLayer(line)

    if name in ("vector_poly", "vector_both", "vector_poly_and_table"):
        poly = QgsVectorLayer(
            "Polygon?crs=EPSG:32650&field=nama:string&field=kepadatan:double",
            "desa_eval",
            "memory",
        )
        f1 = QgsFeature(poly.fields())
        f1.setGeometry(
            QgsGeometry.fromWkt(
                "POLYGON((500500 -1000, 501500 -1000, 501500 1000, 500500 1000, 500500 -1000))"
            )
        )
        f1.setAttributes(["Desa 1", 1200.0])
        poly.dataProvider().addFeatures([f1])
        poly.updateExtents()
        project.addMapLayer(poly)

    if name == "vector_poly_and_table":
        tbl = QgsVectorLayer(
            "NoGeometry?field=nama:string&field=kode:string",
            "tabel_eval",
            "memory",
        )
        ft = QgsFeature(tbl.fields())
        ft.setAttributes(["Desa 1", "D01"])
        tbl.dataProvider().addFeatures([ft])
        project.addMapLayer(tbl)


def run_eval_suite(
    scenarios_path: str,
    provider: str = "fake",
    limit: int = 0,
    report_path: str = "",
) -> list[dict]:
    """Run scenarios against AIGIS tools and optionally write eval_report.md."""
    from qgis.PyQt.QtCore import QCoreApplication
    from qgis.testing import start_app
    from qgis.testing.mocked import get_iface
    from qgis.core import QgsApplication, QgsProject

    start_app()
    qgis_plugins = os.path.join(
        os.environ.get("QGIS_PREFIX_PATH", r"C:\Program Files\QGIS 3.44.4\apps\qgis"),
        "python",
        "plugins",
    )
    if os.path.isdir(qgis_plugins) and qgis_plugins not in sys.path:
        sys.path.append(qgis_plugins)
    try:
        from processing.core.Processing import Processing

        if not QgsApplication.processingRegistry().algorithms():
            Processing.initialize()
    except Exception:
        pass

    from aigis.carto import register_cartography_tools
    from aigis.connectors import register_connector_tools
    from aigis.db import register_database_tools
    from aigis.plugins3p import register_plugin3p_tools
    from aigis.scripting import register_scripting_tools
    from aigis.tools.core_mutate import register_core_mutate_tools
    from aigis.tools.core_read import register_core_read_tools
    from aigis.tools.executor import ToolExecutor
    from aigis.tools.journal import TaskJournal
    from aigis.tools.processing_tools import register_processing_tools
    from aigis.tools.registry import ToolRegistry

    iface = get_iface()
    registry = ToolRegistry()
    journal = TaskJournal()
    register_core_read_tools(registry, iface)
    register_core_mutate_tools(registry, iface, journal)
    proc_ctrl = register_processing_tools(registry, iface, journal)
    register_connector_tools(registry, iface, journal)
    register_database_tools(registry, iface, journal)
    register_cartography_tools(registry, iface, journal)
    register_scripting_tools(registry, iface, journal, proc_ctrl)
    register_plugin3p_tools(registry, iface, journal)

    executor = ToolExecutor(registry)
    executor.confirmationRequested.connect(
        lambda cid, _n, _a, _r: executor.resolve_confirmation(cid, True)
    )

    with open(scenarios_path, "r", encoding="utf-8") as fh:
        scenarios = yaml.safe_load(fh) or []
    if limit > 0:
        scenarios = scenarios[:limit]

    project = QgsProject.instance()
    results = []

    for sc in scenarios:
        _setup_fixture(sc.get("setup", "empty"), project)
        journal.begin_task(sc["id"])
        called_tools = []
        errors = []
        t0 = time.monotonic()

        if provider == "fake":
            for fc in sc.get("fake_calls") or []:
                tname = fc["name"]
                targs = fc.get("args") or {}
                box = {}
                executor.execute_async(tname, targs, lambda out, b=box: b.update(out))
                while not box:
                    QCoreApplication.processEvents()
                    time.sleep(0.005)
                called_tools.append(tname)
                if not box.get("ok"):
                    errors.append(f"{tname}: {box.get('error')}")
        else:
            errors.append(f"Live provider '{provider}' evaluation requires interactive/API run.")

        expected = set(sc.get("expected_tools") or [])
        passed = not errors and expected.issubset(set(called_tools))
        results.append(
            {
                "id": sc["id"],
                "milestone": sc.get("milestone", ""),
                "passed": passed,
                "called": called_tools,
                "errors": errors,
                "duration_ms": int((time.monotonic() - t0) * 1000),
            }
        )

    if report_path:
        lines = [
            f"# AIGIS Evaluation Report ({provider})",
            "",
            f"Passed: {sum(1 for r in results if r['passed'])} / {len(results)}",
            "",
            "| ID | Milestone | Status | Duration (ms) | Tools |",
            "|---|---|---|---|---|",
        ]
        for r in results:
            st = "PASS" if r["passed"] else f"FAIL ({'; '.join(r['errors'])})"
            lines.append(
                f"| {r['id']} | {r['milestone']} | {st} | {r['duration_ms']} | {', '.join(r['called'])} |"
            )
        with open(report_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run AIGIS evaluation suite.")
    parser.add_argument("--provider", default="fake")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--report", default="eval_report.md")
    args = parser.parse_args()

    scenarios_file = os.path.join(REPO_ROOT, "tests", "eval", "scenarios.yaml")
    res = run_eval_suite(
        scenarios_file,
        provider=args.provider,
        limit=args.limit,
        report_path=args.report,
    )
    failed = [r for r in res if not r["passed"]]
    print(f"Eval finished: {len(res) - len(failed)}/{len(res)} passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
