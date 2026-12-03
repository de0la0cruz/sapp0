"""Start Sapp0's private production observer once without blocking the UI."""
import os
from pathlib import Path
import subprocess
import sys
import socket
HERE=Path(__file__).resolve().parent
def start():
    if sys.platform!='darwin':return
    var=HERE/'var';var.mkdir(exist_ok=True)
    with socket.socket() as peer:
        if peer.connect_ex(('127.0.0.1',11654))!=0:
            with (var/'llama-service.log').open('ab') as output:
                subprocess.Popen([str(HERE/'llama.command')],stdin=subprocess.DEVNULL,stdout=output,stderr=output,start_new_session=True)
    with (var/'discern.log').open('ab') as out:
        subprocess.Popen([sys.executable,str(HERE/'governance/discern.py')],stdin=subprocess.DEVNULL,stdout=out,stderr=out,start_new_session=True)
    with (var/'youtube-podcast.log').open('ab') as out:
        subprocess.Popen(['/usr/bin/nice','-n','12',sys.executable,str(HERE/'distribution/youtube_podcasts.py')],stdin=subprocess.DEVNULL,stdout=out,stderr=out,start_new_session=True)
    with (var/'supervision.log').open('ab') as out:
        subprocess.Popen([sys.executable,str(HERE/'manage.py')],stdin=subprocess.DEVNULL,stdout=out,stderr=out,start_new_session=True)
if __name__=='__main__':start()
