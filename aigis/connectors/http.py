"""HTTP helper with Qt event-loop pumping and canvas bbox utilities."""

import threading
import time
from typing import Optional
import urllib.error
import urllib.parse
import urllib.request

from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
)

from ..tools.registry import ToolError

USER_AGENT = "AIGIS-QGIS/0.5.0"


def fetch(
    url: str,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
    data: Optional[bytes] = None,
    timeout: int = 60,
) -> bytes:
    """Perform an HTTP GET or POST request and return raw response bytes."""
    target_url = url
    if params:
        qs = urllib.parse.urlencode(params)
        sep = "&" if "?" in target_url else "?"
        target_url = f"{target_url}{sep}{qs}"

    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)

    scheme = urllib.parse.urlparse(target_url).scheme.lower()
    if scheme not in ("http", "https"):
        raise ToolError(f"Unsupported URL scheme '{scheme}'; only http/https allowed.")

    method = "POST" if data is not None else "GET"
    req = urllib.request.Request(
        target_url, data=data, headers=req_headers, method=method
    )
    opener = urllib.request.build_opener(
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(),
        urllib.request.ProxyHandler(),
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:500]
        raise ToolError(f"HTTP {exc.code} from {url}: {err_body or exc.reason}") from exc
    except Exception as exc:
        raise ToolError(f"HTTP request failed for {url}: {exc}") from exc


def fetch_with_events(
    url: str,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
    data: Optional[bytes] = None,
    timeout: int = 60,
) -> bytes:
    """Execute fetch() in a background thread while keeping Qt events responsive."""
    box: dict = {}

    def _worker():
        try:
            box["data"] = fetch(
                url, params=params, headers=headers, data=data, timeout=timeout
            )
        except Exception as exc:
            box["error"] = exc

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    deadline = time.monotonic() + float(timeout) + 5.0
    while t.is_alive() and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)

    if t.is_alive():
        raise ToolError(f"Request timed out after {timeout}s: {url}")
    if "error" in box:
        err = box["error"]
        if isinstance(err, ToolError):
            raise err
        raise ToolError(str(err))
    return box.get("data", b"")


def canvas_bbox_wgs84(iface) -> list[float]:
    """Return the current QGIS map canvas extent as [minx, miny, maxx, maxy] in EPSG:4326."""
    canvas = iface.mapCanvas() if iface is not None else None
    if canvas is None:
        raise ToolError("No map canvas available; provide an explicit [minx, miny, maxx, maxy] bbox.")

    ext = canvas.extent()
    if ext.isEmpty() or ext.width() == 0 or ext.height() == 0:
        raise ToolError("Map canvas extent is empty; zoom to an area or provide an explicit bbox.")

    src_crs = canvas.mapSettings().destinationCrs()
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    if src_crs.isValid() and src_crs != wgs84:
        xform = QgsCoordinateTransform(src_crs, wgs84, QgsProject.instance())
        ext = xform.transformBoundingBox(ext)

    return [
        float(ext.xMinimum()),
        float(ext.yMinimum()),
        float(ext.xMaximum()),
        float(ext.yMaximum()),
    ]
