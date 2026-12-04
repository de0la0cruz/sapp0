# sapp0-elevenlabs-host-hook-v1
from pathlib import Path
import os
import sys

portable = (Path.home()/'Library/Application Support/Sapp0/Narration Runtime/current'
            if sys.platform == 'darwin' else
            Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share'))/'sapp0/narration/current')
desktop = Path.home()/'Desktop/Sapp0.app/Contents/Resources'
resources = Path(os.environ.get('SAPP0_RESOURCES', desktop if (desktop/'deploy/elevenlabs-hosts/weekly_voice.py').exists() else portable))
sys.path.insert(0, str(resources/'deploy/elevenlabs-hosts'))
from weekly_voice import run

if __name__ == '__main__':
    raise SystemExit(run('chunks',Path(__file__).resolve().parent))
