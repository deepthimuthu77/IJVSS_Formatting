"""Per-user shortcuts for the local web workspace. No administrator access."""
import ast
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import struct
import subprocess
import sys

from .startup import platform_name

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / '.venv' / 'reflint-web.json'
DEFAULT_PORT = 8767

# Paths go through environment variables, never PowerShell source.
WINDOWS_LINK = r"""
$ErrorActionPreference = 'Stop'
$folder = if ($env:REFLINT_ACTION -eq 'desktop') {
    [Environment]::GetFolderPath('DesktopDirectory')
} else { [Environment]::GetFolderPath('Programs') }
if (!$folder) { throw 'Start menu unavailable' }
$path = Join-Path $folder 'RefLint.lnk'
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($path)
$arguments = '"' + (Join-Path $env:REFLINT_ROOT 'start.py') + '"'
if (Test-Path -LiteralPath $path) {
    if ($link.TargetPath -eq $env:REFLINT_TARGET -and $link.Arguments -eq $arguments) {
        if ($env:REFLINT_ACTION -ne 'pin') { exit 0 }
        $item = (New-Object -ComObject Shell.Application).NameSpace($folder).ParseName('RefLint.lnk')
        foreach ($verb in $item.Verbs()) {
            $label = $verb.Name.Replace('&', '')
            if ($label -eq 'Unpin from Start') { exit 3 }
            if ($label -eq 'Pin to Start') { $verb.DoIt(); exit 4 }
        }
        & "$env:SystemRoot\explorer.exe" "/select,`"$path`""
        exit 5
    }
    if ($link.TargetPath -ne (Join-Path $env:REFLINT_ROOT 'Start RefLint.cmd') -or
        $link.Arguments -or $link.Description -ne 'Open RefLint in your browser') { exit 2 }
}
$link.TargetPath = $env:REFLINT_TARGET
$link.Arguments = $arguments
$link.WorkingDirectory = $env:REFLINT_ROOT
$link.Description = 'Open RefLint in your browser'
$link.IconLocation = $env:REFLINT_ICON + ',0'
$link.Save()
if (!(Test-Path -LiteralPath $path)) { throw 'Shortcut was not created' }
"""


def windows_link(root, action='install'):
    # Package the bundled 32x32 PNG as a single-image Windows icon.
    icon = root / '.venv' / 'reflint.ico'
    png = (root / 'addin' / 'icon.png').read_bytes()
    if not icon.exists():
        icon.write_bytes(struct.pack('<HHHBBBBHHII', 0, 1, 1, 32, 32, 0, 0, 1, 32, len(png), 22) + png)
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-Command', WINDOWS_LINK],
                            env=dict(os.environ, REFLINT_ROOT=str(root), REFLINT_ICON=str(icon),
                                     REFLINT_ACTION=action,
                                     REFLINT_TARGET=str(root / '.venv' / 'Scripts' / 'python.exe')),
                            capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    success = 'desktop' if action == 'desktop' else 'start'
    return {0: success, 2: 'conflict', 3: 'pinned', 4: 'requested',
            5: 'explorer'}.get(result.returncode, 'unavailable')


def desktop_entry(root):
    script = str(root / 'Start RefLint.command')
    if any(c in script for c in '\r\n'):
        raise ValueError('Unsupported path')
    escaped = ''.join(('\\' if c in '"\x60$\\' else '') + c for c in script)
    quoted = escaped.replace('\\', '\\\\').replace('%', '%%')
    icon = str(root / 'addin' / 'icon.png').replace('\\', '\\\\')
    return ('[Desktop Entry]\nType=Application\nName=RefLint\n'
            f'Exec=/bin/sh "{quoted}"\nIcon={icon}\nTerminal=true\nCategories=Office;\n')


def install_shortcut(root=ROOT):
    system = platform_name()
    try:
        if system == 'Windows':
            return windows_link(root)
        if system == 'macOS':
            target = Path.home() / 'Desktop' / 'RefLint.command'
            content = '#!/bin/sh\nexec /bin/sh ' + shlex.quote(str(root / 'Start RefLint.command')) + '\n'
            location = 'desktop'
        else:
            if not (os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY')):
                return 'manual'
            base = Path(os.getenv('XDG_DATA_HOME', ''))
            if not base.is_absolute():
                base = Path.home() / '.local/share'
            target = base / 'applications/reflint.desktop'
            target.parent.mkdir(parents=True, exist_ok=True)
            content = desktop_entry(root)
            location = 'applications'
        if target.is_symlink():
            return 'conflict'
        if target.exists():
            if not target.is_file() or target.read_text(encoding='utf-8') != content:
                return 'conflict'
        else:
            with target.open('x', encoding='utf-8', newline='\n') as handle:
                handle.write(content)
        if location == 'desktop':
            target.chmod(0o700)
        return location
    except (OSError, ValueError, subprocess.SubprocessError):
        return 'unavailable'


def pin_gnome():
    tool = shutil.which('gsettings')
    if not tool:
        return 'linux-help'
    settings = ['org.gnome.shell', 'favorite-apps']

    def favorites():
        raw = subprocess.check_output([tool, 'get', *settings], text=True, timeout=4)
        items = ast.literal_eval(raw.strip().removeprefix('@as '))
        if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
            raise ValueError('Unexpected favorites format')
        return items

    items = favorites()
    if 'reflint.desktop' in items:
        return 'pinned'
    subprocess.run([tool, 'set', *settings, repr([*items, 'reflint.desktop'])],
                   check=True, timeout=4, capture_output=True)
    return 'pinned' if 'reflint.desktop' in favorites() else 'linux-help'


def pin_shortcut(action):
    """Only act on RefLint's own preconfigured launcher."""
    try:
        location = install_shortcut()
        if location == 'start':
            return windows_link(ROOT, action)
        if action != 'pin':
            return 'unavailable'
        if location == 'desktop':
            target = Path.home() / 'Desktop' / 'RefLint.command'
            dock = shutil.which('dockutil')
            if dock:
                listing = subprocess.check_output([dock, '--list'], text=True, timeout=5)
                if target.as_uri() in listing.split():
                    return 'pinned'
                subprocess.run([dock, '--add', str(target), '--section', 'others'],
                               timeout=10, capture_output=True, check=True)
                return 'requested'
            subprocess.run(['/usr/bin/open', '-R', str(target)], check=True, timeout=5)
            return 'finder'
        if location == 'applications':
            if any(name.casefold() == 'gnome' for name in os.getenv('XDG_CURRENT_DESKTOP', '').split(':')):
                return pin_gnome()
            return 'linux-help'
        return location
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError):
        return 'unavailable'


def previous_workspace():
    """Reuse only this checkout's listener. Never follow redirects or saved URLs."""
    try:
        data = json.loads(STATE.read_text(encoding='utf-8'))
        port, instance = data['port'], data['instance']
        if not (type(port) is int and DEFAULT_PORT <= port <= DEFAULT_PORT + 10
                and isinstance(instance, str) and len(instance) == 32):
            raise ValueError('Invalid workspace state')
    except (OSError, ValueError, KeyError, TypeError):
        return DEFAULT_PORT, False
    client = HTTPConnection('127.0.0.1', port, timeout=1)
    try:
        client.request('GET', '/health')
        response = client.getresponse()
        if response.status == 200:
            info = json.loads(response.read(4096))
            if isinstance(info, dict) and info.get('instance') == instance and info.get('status') == 'ok':
                return port, True
    except (HTTPException, OSError, ValueError):
        pass
    finally:
        client.close()
    return port, False


def remember_workspace(server):
    server.instance = secrets.token_hex(16)
    try:
        state = json.dumps({'port': server.server_port, 'instance': server.instance})
        temporary = STATE.with_suffix('.' + server.instance + '.tmp')
        temporary.write_text(state, encoding='utf-8')
        temporary.replace(STATE)
    except OSError:
        print('Could not remember the web address. Keep the printed address for next time.', file=sys.stderr)
