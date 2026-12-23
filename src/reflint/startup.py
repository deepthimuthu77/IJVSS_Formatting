"""Desktop startup helpers shared by the source launcher and the CLI."""
import os
import sys
import webbrowser
from threading import Thread


def platform_name():
    if sys.platform == 'win32':
        return 'Windows'
    if sys.platform == 'darwin':
        return 'macOS'
    if sys.platform.startswith('linux'):
        return 'Linux'
    return 'Unix'


def open_workspace(url, *, wait=False):
    def launch():
        try:
            if webbrowser.open_new_tab(url):
                return
        except (OSError, webbrowser.Error):
            pass
        print('Open this address in your browser manually:', url, flush=True)

    if platform_name() in ('Linux', 'Unix') and not (
            os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY') or os.getenv('BROWSER')):
        print('No desktop detected. Use the address above or run python -m reflint guide.')
        return
    if wait:
        launch()
    else:
        Thread(target=launch, daemon=True).start()
