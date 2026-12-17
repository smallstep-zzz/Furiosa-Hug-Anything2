"""FHA2 패널 테스트: python3 -m unittest discover -s tests -v   (ssh·NPU·FuryFast 불필요)"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'skills' / 'fha' / 'scripts'
TMP = tempfile.mkdtemp(prefix='fha2panel-')
os.environ['FHA2_HOME'] = f'{TMP}/home'
os.environ['FHA_BAND_FILE'] = f'{TMP}/band.json'
os.environ['FHA_BAND_STORE_DIR'] = f'{TMP}/store'
sys.path.insert(0, str(SCRIPTS))
import fha  # noqa: E402
import panel  # noqa: E402


class PanelTest(unittest.TestCase):
    def setUp(self):
        s = fha.load()
        s['config'].update(host='local', tmpDir=f'{TMP}/cache', workDir=f'{TMP}/work', memGiB=80, friends=False)
        fha.save(s)

    def test_setup_program_binds_inputs_to_state(self):
        prog = panel.setup_program()
        self.assertIn('$host = "local"', prog)
        self.assertIn('Input("memGiB", "80", "number", {required: true, min: 1}, $memGiB)', prog)
        self.assertIn('Form("setup", Buttons([save])', prog)

    def test_literal_escapes_quotes(self):
        self.assertEqual(panel.lit('a"b'), '"a\\"b"')

    def test_submit_setup_saves_config(self):
        r = panel.submit({'kind': 'setup', 'formState': {'$host': 'local', '$memGiB': '60', '$tmpDir': f'{TMP}/c2',
                                                         '$workDir': f'{TMP}/w2', '$friends': 'on'}})
        self.assertEqual(r['saved']['memGiB'], 60)
        c = fha.load()['config']
        self.assertEqual((c['memGiB'], c['tmpDir'], c['friends']), (60, f'{TMP}/c2', True))

    def test_submit_setup_rejects_bad_memory(self):
        with self.assertRaises(SystemExit):
            panel.submit({'kind': 'setup', 'formState': {'$host': 'local', '$memGiB': '0', '$tmpDir': '/a',
                                                         '$workDir': '/b', '$friends': 'off'}})


if __name__ == '__main__':
    unittest.main()
