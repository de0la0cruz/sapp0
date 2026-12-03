"""Dedicated loopback Ollama inference using the host's existing read-only model inputs."""
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
import urllib.request

PORTS=(11652,11653)
@contextmanager
def services():
    runtime=Path.home()/'Library/Application Support/Sapp0/podcast-runtime'
    model_store=Path.home()/'Library/Application Support/agng2 Studio/ollama/models'
    binary=shutil.which("ollama") or '/usr/local/bin/ollama'
    with ExitStack() as stack:
        for port in PORTS:
            env=dict(os.environ,OLLAMA_HOST=f'127.0.0.1:{port}',OLLAMA_MODELS=str(model_store),
                     OLLAMA_NUM_PARALLEL='1',OLLAMA_MAX_LOADED_MODELS='1',OLLAMA_KEEP_ALIVE='30m')
            with socket.socket() as s:
                if s.connect_ex(('127.0.0.1',port))==0:
                    raise RuntimeError(f'Podcast inference port {port} is already in use')
            log=stack.enter_context((runtime/f'ollama-{port}.log').open('ab'))
            proc=subprocess.Popen([binary,'serve'],env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log)
            def stop(child=proc):
                if child.poll() is None:
                    child.terminate()
                    try:child.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()
            stack.callback(stop)
            for _ in range(100):
                if proc.poll() is not None:raise RuntimeError(f'Private podcast runner exited on {port}')
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/version',timeout=1):break
                except OSError:time.sleep(0.2)
            else:raise RuntimeError(f'Private podcast runner did not start on {port}')
        yield
