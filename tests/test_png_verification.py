"""Setup checks screenshot structure without decoding guest pixels."""
import base64
from pathlib import Path
import sys
import unittest

import png

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'plugin'))
from ownmachine.setup_acceptance import verify_png

PIXEL = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk'
    '+A8AAQUBAScY42YAAAAASUVORK5CYII=')


class ScreenshotTests(unittest.TestCase):
    def test_valid_png_and_matching_dimensions(self):
        verify_png(png, PIXEL, 1, 1)
        with self.assertRaisesRegex(ValueError, 'invalid_capture'):
            verify_png(png, PIXEL, 2, 1)

    def test_missing_data_truncation_and_bad_checksums(self):
        for raw in (b'not PNG', PIXEL[:33] + PIXEL[-12:], PIXEL[:-1],
                    PIXEL[:45] + bytes([PIXEL[45] ^ 1]) + PIXEL[46:],
                    PIXEL[:-1] + b'\x00'):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, 'invalid_capture'):
                verify_png(png, raw, 1, 1)
