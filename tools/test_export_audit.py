#!/usr/bin/env python3
"""A failed real audit must never deliver a cached PPTX from an earlier run."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent.parent


class ExportAuditDeliveryTest(unittest.TestCase):
    def test_failed_export_preserves_existing_delivery(self):
        exports = ROOT / 'exports'
        exports.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='audit-delivery-', dir=exports) as temporary:
            directory = Path(temporary)
            index = directory / 'index.html'
            index.write_text('<section class="slide">Synthetic fixture</section>', encoding='utf-8')
            report = directory / 'report'
            report.mkdir()
            (report / 'export.pptx').write_bytes(b'stale cached export')
            delivery = directory / 'delivery.pptx'
            approved = b'existing approved delivery'
            delivery.write_bytes(approved)
            env = dict(os.environ, DECKSTAGE_CHROMIUM_EXECUTABLE=str(directory / 'missing-browser'))
            result = subprocess.run(
                [sys.executable, str(ROOT / 'tools/export_audit.py'),
                 '--index', index.relative_to(ROOT).as_posix(), '--report-dir', str(report),
                 '--out', str(delivery)],
                env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(delivery.read_bytes(), approved,
                             'Failed audit replaced the approved delivery with stale cached bytes')
            self.assertNotIn('导出文件 →', result.stdout)


if __name__ == '__main__':
    unittest.main()
