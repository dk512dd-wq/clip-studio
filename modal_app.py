"""Modal-Variante der GTA-Video-Engine (Ersatz fuer Kaggle).

Start (lokal):  modal run modal_app.py --jobs v01,v02
Secrets in Modal: 'elevenlabs' (ELEVENLABS_API_KEY) und 'github' (GITHUB_TOKEN).
Ergebnisse gehen per git push auf den Zweig gta-engine, wie bei Kaggle.
"""
import json
import re
import os
import shutil
import subprocess
import time
from pathlib import Path

import modal

BRANCH = "gta-engine"
REPO_URL = "github.com/dk512dd-wq/clip-studio.git"
WAN2GP_COMMIT = "58c475d3f6b97bc7d1cc31c12b58a9091423954c"
HFREPO = "DeepBeepMeep/Wan2.1"

# Alles Grosse liegt im Volume und wird nur einmal geladen.
VOL_PATH = "/vol"
WAN2GP = Path(VOL_PATH) / "Wan2GP"
VENV = Path(VOL_PATH) / "venv"
PY = VENV / "bin" / "python"
HF_HOME = Path(VOL_PATH) / "hf_home"
WORK = Path("/tmp/work")      # Arbeitsordner pro Lauf, lokal und schnell
REPO = Path("/tmp/repo")

# Gewichte wie im Kaggle-Notebook (Pfad im HF-Repo)
FILES = [
    "wan2.1_image2video_480p_14B_quanto_mfp16_int8.safetensors",
    "wan2.1_infinitetalk_single_14B_quanto_mfp16_int8.safetensors",
    "umt5-xxl/models_t5_umt5-xxl-enc-quanto_int8.safetensors",
    "umt5-xxl/special_tokens_map.json", "umt5-xxl/spiece.model",
    "umt5-xxl/tokenizer.json", "umt5-xxl/tokenizer_config.json",
    "xlm-roberta-large/models_clip_open-clip-xlm-roberta-large-vit-huge-14-bf16.safetensors",
    "xlm-roberta-large/sentencepiece.bpe.model", "xlm-roberta-large/special_tokens_map.json",
    "xlm-roberta-large/tokenizer.json", "xlm-roberta-large/tokenizer_config.json",
    "Wan2.1_VAE.safetensors", "Wan2.1_VAE_upscale2x_imageonly_real_v1.safetensors",
    "chinese-wav2vec2-base/config.json", "chinese-wav2vec2-base/preprocessor_config.json",
    "chinese-wav2vec2-base/pytorch_model.bin",
]
# Die lightx2v-LoRA laedt WanGP beim ersten Shot selbst in seinen LoRA-Ordner (liegt im Volume).

app = modal.App("gta-engine")
vol = modal.Volume.from_name("gta-engine-weights", create_if_missing=True)

image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-devel-ubuntu22.04", add_python="3.11")
    .apt_install("git", "ffmpeg", "libgl1", "libglib2.0-0", "build-essential", "curl")
    .pip_install("uv", "huggingface_hub", "soundfile", "pillow", "requests")
    # Bilder-Werkzeug (FLUX.2 klein) im System-Python, wie Schritt 2 im Notebook
    .pip_install("git+https://github.com/huggingface/diffusers.git", "transformers", "accelerate", "torch")
    .env({"HF_HOME": str(HF_HOME), "MPLBACKEND": "Agg", "PYTHONUNBUFFERED": "1"})
)

secrets = [modal.Secret.from_name("elevenlabs"), modal.Secret.from_name("github")]


def sh(cmd, check=True, cwd=None, env=None):
    shown = cmd if isinstance(cmd, str) else " ".join(map(str, cmd))[:300]
    shown = re.sub(r"x-access-token:[^@]+@", "x-access-token:***@", shown)
    print("$", shown, flush=True)
    r = subprocess.run(cmd, shell=isinstance(cmd, str), cwd=cwd, env=env)
    if check and r.returncode != 0:
        raise RuntimeError(f"Befehl fehlgeschlagen (Code {r.returncode})")
    return r.returncode


def setup_wan():
    """WanGP, venv und Gewichte einmalig ins Volume legen (wie Schritt 3 und 4 im Notebook)."""
    t = time.time()
    Path(VOL_PATH).mkdir(parents=True, exist_ok=True)
    if not (WAN2GP / "wgp.py").exists():
        sh(f"git init -q {WAN2GP} && cd {WAN2GP} && git remote add origin https://github.com/deepbeepmeep/Wan2GP.git "
           f"&& (git fetch -q --depth 1 origin {WAN2GP_COMMIT} || git fetch -q --depth 1 origin main) "
           f"&& git checkout -q FETCH_HEAD")
        f = WAN2GP / "preprocessing/matanyone/tools/interact_tools.py"
        if f.exists():
            f.write_text(f.read_text().replace("matplotlib.use('TkAgg')", "matplotlib.use('Agg')"))
    if not PY.exists():
        sh(f"uv venv -q -p 3.11 {VENV}")
        sh(f"uv pip install -q --python {PY} torch==2.10.0 torchvision==0.25.0 torchaudio==2.10.0 "
           f"-r {WAN2GP}/requirements.txt", cwd=str(WAN2GP))
    ck = WAN2GP / "ckpts"
    ck.mkdir(exist_ok=True)
    missing = [f for f in FILES if not (ck / f).exists()]
    if missing:
        code = (
            "import sys\nfrom huggingface_hub import hf_hub_download\n"
            "for f in sys.argv[2:]:\n"
            f"    hf_hub_download(repo_id='{HFREPO}', filename=f, local_dir=sys.argv[1]); print('ok', f, flush=True)\n"
        )
        Path(VOL_PATH, "dl.py").write_text(code)
        sh([str(PY), str(Path(VOL_PATH, "dl.py")), str(ck)] + missing)
    vol.commit()
    print(f"Einrichtung fertig in {(time.time()-t)/60:.1f} min", flush=True)


def extract_runner(nb_path: Path, dst: Path):
    """Holt run_shots.py aus der %%writefile-Zelle des Notebooks, damit es nur eine Quelle gibt."""
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    for c in nb["cells"]:
        src = "".join(c["source"])
        if src.startswith("%%writefile") and "run_shots.py" in src.split("\n", 1)[0]:
            dst.write_text(src.split("\n", 1)[1], encoding="utf-8")
            return
    raise RuntimeError("run_shots.py nicht im Notebook gefunden")


@app.function(image=image, volumes={VOL_PATH: vol}, secrets=secrets, gpu="A100-40GB", timeout=3 * 3600)
def setup_weights():
    """Einmalig: Gewichte ins Volume laden (kostet nur kurz GPU-Zeit, kann auch ohne GPU laufen)."""
    setup_wan()


@app.function(image=image, volumes={VOL_PATH: vol}, secrets=secrets, gpu="A100-40GB", timeout=3 * 3600)
def run_engine(jobs: list[str]):
    """Startet engine.py fuer die Job-Liste. Ergebnisse gehen per git push auf den Zweig gta-engine."""
    t0 = time.time()
    setup_wan()  # tut nichts, wenn alles im Volume liegt
    token = os.environ["GITHUB_TOKEN"]
    url = f"https://x-access-token:{token}@{REPO_URL}"
    if REPO.exists():
        shutil.rmtree(REPO)
    sh(["git", "clone", "-q", "--depth", "1", "-b", BRANCH, url, str(REPO)])
    # Job-Liste aus dem Aufruf in RUN.json setzen (nur lokal im Lauf, wird nicht eingecheckt)
    run_path = REPO / "RUN.json"
    run = json.loads(run_path.read_text())
    run["jobs"] = jobs
    run["wait_stills"] = False
    run["max_hours"] = 2.6   # Puffer vor dem 3-Stunden-Timeout, damit der letzte Push noch klappt
    run_path.write_text(json.dumps(run, indent=1))
    sh("git config user.email engine@modal && git config user.name engine", cwd=str(REPO), check=False)
    sh("git update-index --assume-unchanged RUN.json", cwd=str(REPO), check=False)

    runner = Path(VOL_PATH) / "run_shots.py"
    extract_runner(REPO / "gta_engine.ipynb", runner)
    WORK.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    code = sh(["python", str(REPO / "engine.py"), "--repo", str(REPO), "--work", str(WORK), "--branch", BRANCH,
               "--wan-py", str(PY), "--wan-root", str(WAN2GP), "--runner", str(runner), "--img-gpu", "0"],
              env=env, check=False)
    done = [j for j in jobs if (REPO / "out" / j / f"{j}.mp4").exists()]
    minutes = (time.time() - t0) / 60
    print(f"Fertig: {done} von {jobs}. Gesamtzeit {minutes:.1f} min", flush=True)
    return {"jobs": jobs, "fertig": done, "minuten": round(minutes, 1), "exitcode": code}


@app.local_entrypoint()
def main(jobs: str = "v01", setup: bool = False, spawn: bool = False):
    """modal run modal_app.py --jobs v01,v02   (mit --setup nur Gewichte laden, mit --spawn ohne Warten)"""
    if setup:
        setup_weights.remote()
        return
    liste = [j.strip() for j in jobs.split(",") if j.strip()]
    if spawn:
        call = run_engine.spawn(liste)
        print("Gestartet:", liste, call.object_id)
        return
    print(run_engine.remote(liste))
