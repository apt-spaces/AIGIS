"""Unit tests for BM25 Processing algorithm search and ID/EN synonyms."""

from pathlib import Path
import sys
import unittest

REPO_ROOT = str(Path(__file__).resolve().parents[2])
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from aigis.processing_index.bm25 import ProcessingIndex


SAMPLE_DOCS = [
    {
        "id": "native:buffer",
        "name": "Buffer",
        "group": "Vector geometry",
        "provider": "native",
        "tags": ["buffer", "grow", "distance"],
        "short_description": "Computes a buffer area for all features in an input layer.",
    },
    {
        "id": "native:clip",
        "name": "Clip",
        "group": "Vector overlay",
        "provider": "native",
        "tags": ["clip", "cut", "overlay"],
        "short_description": "Clips a vector layer using the features of an additional polygon layer.",
    },
    {
        "id": "native:dissolve",
        "name": "Dissolve",
        "group": "Vector geometry",
        "provider": "native",
        "tags": ["dissolve", "merge", "union"],
        "short_description": "Combines features into single features based on common attributes.",
    },
    {
        "id": "native:reprojectlayer",
        "name": "Reproject layer",
        "group": "Vector general",
        "provider": "native",
        "tags": ["reproject", "crs", "projection"],
        "short_description": "Reprojects a vector layer into a different CRS.",
    },
    {
        "id": "gdal:cliprasterbyextent",
        "name": "Clip raster by extent",
        "group": "Raster extraction",
        "provider": "gdal",
        "tags": ["clip", "crop", "raster"],
        "short_description": "Clips any GDAL-supported raster file to a given extent.",
    },
]


class TestProcessingBm25(unittest.TestCase):
    """Verify BM25 ranking, Indonesian synonym expansion, and provider filter."""

    def setUp(self):
        self.index = ProcessingIndex()
        self.index.build_from_docs(SAMPLE_DOCS)

    def test_indonesian_synonyms(self):
        self.assertEqual(self.index.search("potong")[0]["id"], "native:clip")
        self.assertEqual(self.index.search("penyangga")[0]["id"], "native:buffer")
        self.assertEqual(self.index.search("lebur")[0]["id"], "native:dissolve")
        self.assertEqual(
            self.index.search("proyeksi")[0]["id"], "native:reprojectlayer"
        )

    def test_provider_filter(self):
        matches = self.index.search("potong", provider="gdal")
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["id"], "gdal:cliprasterbyextent")


if __name__ == "__main__":
    unittest.main()
