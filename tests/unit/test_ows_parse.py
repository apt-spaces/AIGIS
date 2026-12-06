"""Unit tests for WMS/WFS GetCapabilities XML parsing."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.connectors.ows import parse_ows_capabilities

WMS_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<WMS_Capabilities xmlns="http://www.opengis.net/wms" version="1.3.0">
  <Capability>
    <Layer>
      <Title>Root</Title>
      <Layer>
        <Name>roads</Name>
        <Title>Road Network</Title>
        <CRS>EPSG:4326</CRS>
      </Layer>
    </Layer>
  </Capability>
</WMS_Capabilities>"""

WFS_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<wfs:WFS_Capabilities xmlns:wfs="http://www.opengis.net/wfs/2.0">
  <FeatureTypeList>
    <FeatureType>
      <Name>topp:states</Name>
      <Title>USA States</Title>
      <DefaultCRS>urn:ogc:def:crs:EPSG::4326</DefaultCRS>
    </FeatureType>
  </FeatureTypeList>
</wfs:WFS_Capabilities>"""


class TestOwsParse(unittest.TestCase):
    """Verify XML namespace-agnostic WMS and WFS capability parsing."""

    def test_parse_wms(self):
        layers = parse_ows_capabilities(WMS_XML, "WMS")
        self.assertEqual(len(layers), 1)
        self.assertEqual(layers[0]["name"], "roads")
        self.assertEqual(layers[0]["crs"], ["EPSG:4326"])

    def test_parse_wfs(self):
        layers = parse_ows_capabilities(WFS_XML, "WFS")
        self.assertEqual(len(layers), 1)
        self.assertEqual(layers[0]["name"], "topp:states")


if __name__ == "__main__":
    unittest.main()
