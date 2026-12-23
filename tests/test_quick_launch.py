import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from reflint import quick_launch as launch
from reflint.addin_api import main


class ShortcutTests(unittest.TestCase):
    def test_windows_distinguishes_requested_pinned_and_manual_results(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'SystemRoot': temp}), \
                patch('subprocess.CREATE_NO_WINDOW', 0, create=True), patch('subprocess.run') as run:
            root = Path(temp) / 'A folder & more'
            (root / 'addin').mkdir(parents=True)
            (root / '.venv').mkdir()
            (root / 'addin' / 'icon.png').write_bytes(b'icon')
            for code, expected in [(2, 'conflict'), (3, 'pinned'), (4, 'requested'), (5, 'explorer')]:
                run.return_value.returncode = code
                self.assertEqual(launch.windows_link(root, 'pin'), expected)
                self.assertEqual(run.call_args.kwargs['env']['REFLINT_ROOT'], str(root))
                self.assertNotIn(str(root), run.call_args.args[0][-1])
            run.return_value.returncode = 0
            self.assertEqual(launch.windows_link(root, 'desktop'), 'desktop')
            self.assertEqual(run.call_args.kwargs['env']['REFLINT_ACTION'], 'desktop')

    def test_mac_launcher_quotes_paths_and_preserves_existing_files(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(Path, 'home', return_value=Path(temp)), \
                patch.object(launch, 'platform_name', return_value='macOS'):
            desktop = Path(temp) / 'Desktop'
            desktop.mkdir()
            root = Path(temp) / "My team's folder"
            self.assertEqual(launch.install_shortcut(root), 'desktop')
            self.assertEqual(launch.install_shortcut(root), 'desktop')
            script = desktop / 'RefLint.command'
            import shlex
            self.assertEqual(shlex.split(script.read_text().splitlines()[1]),
                             ['exec', '/bin/sh', str(root / 'Start RefLint.command')])
            script.write_text('existing')
            self.assertEqual(launch.install_shortcut(root), 'conflict')
            self.assertEqual(script.read_text(), 'existing')

    def test_linux_entry_and_headless_mode(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(launch, 'platform_name', return_value='Linux'), \
                patch.dict(os.environ, {'XDG_DATA_HOME': temp}, clear=True):
            root = Path(temp) / 'Folder $x 90%'
            self.assertEqual(launch.install_shortcut(root), 'manual')
            os.environ['DISPLAY'] = ':1'
            self.assertEqual(launch.install_shortcut(root), 'applications')
            text = (Path(temp) / 'applications/reflint.desktop').read_text()
            self.assertIn(r'Folder \\$x 90%%', text)
            self.assertIn('Terminal=true', text)
            self.assertEqual(launch.install_shortcut(root), 'applications')

    def test_pin_preserves_existing_gnome_favorites_and_avoids_duplicates(self):
        with patch('shutil.which', return_value='/usr/bin/gsettings'), \
                patch('subprocess.check_output', side_effect=["['a.desktop']", "['a.desktop','reflint.desktop']",
                                                              "['a.desktop','reflint.desktop']"]), \
                patch('subprocess.run') as run:
            self.assertEqual(launch.pin_gnome(), 'pinned')
            self.assertEqual(launch.pin_gnome(), 'pinned')
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][-1], "['a.desktop', 'reflint.desktop']")

    def test_pin_dock_adds_launcher_only_once(self):
        target = Path.home() / 'Desktop' / 'RefLint.command'
        with patch.object(launch, 'install_shortcut', return_value='desktop'), \
                patch('shutil.which', return_value='/opt/homebrew/bin/dockutil'), \
                patch('subprocess.check_output', side_effect=['', target.as_uri()]), \
                patch('subprocess.run') as run:
            self.assertEqual(launch.pin_shortcut('pin'), 'requested')
            self.assertEqual(launch.pin_shortcut('pin'), 'pinned')
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0][1:], ['--add', str(target), '--section', 'others'])

    def test_pin_dock_reveals_launcher_if_dockutil_missing(self):
        with patch.object(launch, 'install_shortcut', return_value='desktop'), \
                patch('shutil.which', return_value=None), patch('subprocess.run') as run:
            self.assertEqual(launch.pin_shortcut('pin'), 'finder')
            self.assertEqual(run.call_args.args[0][:2], ['/usr/bin/open', '-R'])

    def test_workspace_only_reopens_matching_local_server(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(launch, 'STATE', Path(temp) / 'state'), \
                patch.object(launch, 'HTTPConnection') as http:
            server = Mock(server_port=8769)
            launch.remember_workspace(server)
            response = http.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"status":"ok","instance":"different"}'
            self.assertEqual(launch.previous_workspace(), (8769, False))
            response.read.return_value = json.dumps({'status': 'ok', 'instance': server.instance}).encode()
            self.assertEqual(launch.previous_workspace(), (8769, True))
            http.assert_called_with('127.0.0.1', 8769, timeout=1)
            launch.STATE.write_text('{"port":80,"instance":"invalid"}')
            self.assertEqual(launch.previous_workspace(), (8767, False))
            self.assertEqual(http.call_count, 2)

    def test_second_launch_opens_existing_instance(self):
        with patch.object(launch, 'previous_workspace', return_value=(8769, True)), \
                patch('reflint.addin_api.open_workspace') as browser, \
                patch('reflint.addin_api.WorkspaceServer') as server:
            main(['--web', '--port', '8767'], launch=True, fallback_port=True)
            browser.assert_called_once_with('http://localhost:8769', wait=True)
            server.assert_not_called()
