import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from reflint.__main__ import main
from reflint.addin_api import Handler, WorkspaceServer
from reflint.startup import open_workspace, platform_name


class CliTests(unittest.TestCase):
    def output(self, *args):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(list(args)), 0)
        return output.getvalue()

    def test_first_run(self):
        with patch('sys.stdin.isatty', return_value=True), patch('builtins.input', return_value=''), \
                patch('reflint.pipeline.lookup') as lookup, patch('reflint.pipeline.extract') as extract:
            demo = self.output('guide')
            self.assertIn('Welcome', demo)
            self.assertIn('Editorial 1 | Verify only 1', demo)
            self.assertIn('Preview', demo)
            lookup.assert_not_called()
            extract.assert_not_called()
        with patch('sys.stdin.isatty', return_value=False):
            self.assertIn('usage:', self.output())

    def test_check_is_read_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'citations.txt'
            raw = 'References\n\nC. Lee (2023) Steering systems.\n'.encode('utf-8-sig')
            path.write_bytes(raw)
            result = json.loads(self.output('check', str(path), '--json'))
            self.assertFalse(result['online'])
            self.assertEqual(result['references'][0]['route'], 'editorial')
            self.assertEqual(path.read_bytes(), raw)
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                main(['check', str(path), '--search-titles'])
            self.assertEqual(error.exception.code, 2)

    def test_web_choice(self):
        with patch('sys.stdin.isatty', return_value=True), patch('builtins.input', return_value='3'), \
                patch('reflint.addin_api.main') as serve:
            self.assertIn('Keep this window open', self.output())
            serve.assert_called_once_with(['--web', '--port', '8767'], launch=True, fallback_port=True)
            self.output('web', '--port', '0', '--no-ml', '--no-browser')
            serve.assert_called_with(['--web', '--port', '0', '--no-ml'], launch=False, fallback_port=False)

    def test_platform_and_headless_launch(self):
        for system, label in [('win32', 'Windows'), ('darwin', 'macOS'), ('linux', 'Linux'),
                              ('freebsd14', 'Unix')]:
            with patch('sys.platform', system):
                self.assertEqual(platform_name(), label)
        with patch('sys.platform', 'linux'), patch.dict('os.environ', {}, clear=True), \
                patch('reflint.startup.Thread') as thread, redirect_stdout(StringIO()) as output:
            open_workspace('http://127.0.0.1:8767')
            thread.assert_not_called()
            self.assertIn('No desktop', output.getvalue())

    def test_auto_launch_uses_actual_bound_port(self):
        with WorkspaceServer(('127.0.0.1', 0), Handler) as live, \
                patch.object(WorkspaceServer, 'serve_forever'), \
                patch('reflint.addin_api.open_workspace') as launch, \
                patch('reflint.addin_api.load_doi_titles', return_value={}), redirect_stdout(StringIO()):
            from reflint import addin_api
            addin_api.main(['--web', '--port', str(live.server_port), '--no-ml'],
                           launch=True, fallback_port=True)
            address, = launch.call_args.args
            self.assertRegex(address, r'^http://127\.0\.0\.1:[1-9]\d*$')
            self.assertNotEqual(address, f'http://127.0.0.1:{live.server_port}')

    def test_cannot_share_a_listening_port(self):
        with WorkspaceServer(('127.0.0.1', 0), Handler) as live:
            with self.assertRaises(OSError):
                with WorkspaceServer(live.server_address, Handler):
                    self.fail('A second server claimed the same port.')
