"""Start RefLint from a source checkout without shell activation."""
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
from reflint.startup import platform_name


def environment():
    folder = ROOT / '.venv'
    python = folder / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    if not python.is_file() or subprocess.call([str(python), '-I', '-c', 'import pip'],
                                               stderr=subprocess.DEVNULL):
        if not python.is_file() and folder.exists() and any(folder.iterdir()):
            raise RuntimeError('This .venv belongs to another setup. Use a fresh copy of RefLint.')
        print('Preparing a private Python environment in the RefLint folder...', file=sys.stderr)
        try:
            subprocess.run([sys.executable, '-m', 'venv', str(folder)], check=True)
        except subprocess.CalledProcessError:
            hint = 'On Debian or Ubuntu, run sudo apt install python3-venv.' if platform_name() == 'Linux' else (
                'Install Python with venv and pip from https://www.python.org/downloads/.')
            raise RuntimeError('Could not create the environment. ' + hint + ' Then start RefLint again.')
    if not (folder / 'pyvenv.cfg').is_file():
        raise RuntimeError('Expected a Python virtual environment in .venv. Use a fresh copy of RefLint.')
    probe = subprocess.run([str(python), '-I', '-c',
                            'from importlib.util import find_spec; import sys; '
                            'sys.exit(not all(find_spec(m) for m in sys.argv[1:]))',
                            'lxml', 'sklearn', 'joblib', 'bibtexparser', 'rispy'])
    if probe.returncode:
        print('Downloading Python packages for the first run. This may take a few minutes.', file=sys.stderr)
        try:
            subprocess.run([str(python), '-I', '-m', 'pip', 'install', '--disable-pip-version-check',
                            '-r', str(ROOT / 'requirements.txt')], check=True, stdout=sys.stderr)
        except subprocess.CalledProcessError:
            raise RuntimeError('Setup could not install the packages. Check your internet connection '
                               'and the Python prerequisites in README.md, then try again.')
    return python


def main():
    print('Starting RefLint for ' + platform_name(), file=sys.stderr)
    if sys.version_info < (3, 11):
        print('Install Python 3.11 or newer and try again. See README.md for your platform.')
        return 1
    try:
        python = environment()
        args = sys.argv[1:] or ['web']
        if args == ['word']:
            certs = ROOT / 'addin/certs'
            if not all((certs / name).is_file() for name in ('localhost.pem', 'localhost-key.pem')):
                raise RuntimeError('Open RefLint setup and complete the Word certificate step first.')
            command = ['reflint.addin_api', '--host', '127.0.0.1', '--port', '8765',
                       '--cert', str(certs / 'localhost.pem'), '--key', str(certs / 'localhost-key.pem')]
        else:
            command = ['reflint', *args]
        return subprocess.call([str(python), '-m', *command],
                               env=dict(os.environ, PYTHONPATH=str(ROOT / 'src')))
    except (OSError, RuntimeError) as exc:
        print(f'Could not start RefLint. {exc}', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    sys.exit(main())
