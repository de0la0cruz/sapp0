"""Install the isolated French podcast runtime. The live worker requires no cloud API."""
import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from narration_policy import require_generation_provider
require_generation_provider('piper', 'local')

runtime=Path.home() / "Library/Application Support/Sapp0/podcast-runtime"
voice=runtime/"upmc"
voice.mkdir(parents=True,exist_ok=True)
uv=shutil.which("uv") or "/opt/homebrew/bin/uv"
python=runtime/"venv/bin/python"
if not python.is_file():
    subprocess.run([uv,"venv","--python","3.11",str(python.parent.parent)],check=True)
subprocess.run([uv,"pip","install","--python",str(python),"piper-tts==1.8.0","onnxruntime==1.32.0"],check=True)
base="https://huggingface.co/rhasspy/piper-voices/resolve/9642c3d66c983be64ac78d7c95eaa30aee17f638/fr/fr_FR/upmc/medium/"
assets={
    "fr_FR-upmc-medium.onnx":"5fb1f33170653efe62f5d209d7c89743c5402e24e6010cb0b66cd39ec836e315",
    "fr_FR-upmc-medium.onnx.json":"ee6df9a4ee72b042c0f8dc666bf3045c8a0c126c71b7bc5e45d2c61bcbdf8954",
    "MODEL_CARD":"a2bfe31ce1df02777c4e9e7c29f2cb212ad23f6f7cfd582e39e5b486c499b055",
}
for filename,expected in assets.items():
    path=voice/filename
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest()==expected:
        continue
    with tempfile.NamedTemporaryFile(dir=voice,prefix=".download-") as stream:
        subprocess.run(["curl","-fsSL","--retry","2",base+filename,"-o",stream.name],check=True)
        if hashlib.sha256(Path(stream.name).read_bytes()).hexdigest()!=expected:
            raise ValueError("Voice download integrity check failed")
        temp=voice/(filename+".verified-new")
        shutil.copyfile(stream.name,temp)
        os.replace(temp,path)
for model in ("gemma4:12b","qwen3.5:latest"):
    if subprocess.run(["ollama","show",model],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
        subprocess.run(["ollama","pull",model],check=True)
# Keep changing state under Application Support while exposing the documented app location.
root = Path(__file__).resolve().parent
link = root / "status.json"
target = runtime / "status.json"
if link.is_symlink() and link.readlink() != target:
    temp_link = root / ".new-status-link"
    temp_link.symlink_to(target)
    os.replace(temp_link, link)
elif not link.exists() and not link.is_symlink():
    link.symlink_to(target)
elif link.exists() and not link.is_symlink():
    if not target.exists():
        shutil.copy2(link, target)
    if target.read_bytes() == link.read_bytes():
        temp_link = root / ".new-status-link"
        temp_link.symlink_to(target)
        os.replace(temp_link, link)
    else:
        raise RuntimeError("Two different status snapshots require reconciliation before installing the live link.")
print("The French podcast runtime is ready.")
