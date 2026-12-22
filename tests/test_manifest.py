from pathlib import Path
from struct import unpack
from unittest import TestCase
from xml.etree import ElementTree


class WordManifest(TestCase):
    def test_native_word_uses_png_icon(self):
        assets = Path(__file__).parents[1] / 'addin'
        manifest = ElementTree.parse(assets / 'manifest.xml')
        icon = manifest.find('{*}IconUrl').attrib['DefaultValue']
        self.assertEqual(icon, 'https://localhost:8765/icon.png')
        png = (assets / 'icon.png').read_bytes()
        self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(unpack('>II', png[16:24]), (32, 32))
