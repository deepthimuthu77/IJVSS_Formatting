import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from reflint.__main__ import main
from reflint.addin_api import Handler, WorkspaceServer


class CliTests(unittest.TestCase):
    def output(self, *args):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(main(list(args)), 0)
        return output.getvalue()

    def test_first_run(self):
        with patch('sys.stdin.isatty', return_value=True), patch('builtins.input', return_value=''), \
                patch('reflint.pipeline.lookup') as lookup, patch('reflint.pipeline.extract') as extract:
            demo = self.output()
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
            self.assertIn('browser', self.output())
            serve.assert_called_once_with(['--web', '--port', '8767'])
            self.output('web', '--port', '0', '--no-ml')
            serve.assert_called_with(['--web', '--port', '0', '--no-ml'])

    def test_cannot_share_a_listening_port(self):
        with WorkspaceServer(('127.0.0.1', 0), Handler) as live:
            with self.assertRaises(OSError):
                with WorkspaceServer(live.server_address, Handler):
                    self.fail('A second server claimed the same port.')
