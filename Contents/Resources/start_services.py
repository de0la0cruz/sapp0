"""Start Sapp0's private production observer once without blocking the UI."""
import os
from pathlib import Path
import subprocess
import sys
HERE=Path(__file__).resolve().parent
def start():
    if sys.platform!='darwin':return
    var=HERE/'var';var.mkdir(exist_ok=True)
    with (var/'supervision.log').open('ab') as out:
        subprocess.Popen([sys.executable,str(HERE/'manage.py')],stdin=subprocess.DEVNULL,stdout=out,stderr=out,start_new_session=True)
if __name__=='__main__':start()
