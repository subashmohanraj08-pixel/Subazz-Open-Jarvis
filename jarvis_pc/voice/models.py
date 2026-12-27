"""The offline speech model (Vosk, about 36 MB). Downloaded once, from its publisher, on request."""
from __future__ import annotations

import os
import shutil
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from ..config import home_dir

NAME = "vosk-model-small-en-in-0.4"          # English, Indian accent, Apache-2.0
URL = f"https://alphacephei.com/vosk/models/{NAME}.zip"
MAX_DOWNLOAD = 150 * 1024 * 1024
MAX_UNPACKED = 400 * 1024 * 1024


def model_dir(cfg) -> Path:
    custom = str(cfg.get("wake_model") or "").strip()
    return Path(os.path.expanduser(custom)) if custom else home_dir() / "models" / NAME


def installed(cfg) -> bool:
    return (model_dir(cfg) / "am" / "final.mdl").exists()


def safe_unpack(archive: Path, target: Path) -> None:
    """Unpack a zip without letting any entry write outside the target folder, and without a zip bomb."""
    target = target.resolve()
    with zipfile.ZipFile(archive) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
            raise ValueError("the archive is far larger than expected")
        for info in z.infolist():
            dest = (target / info.filename).resolve()
            if dest != target and target not in dest.parents:
                raise ValueError(f"unsafe path in archive: {info.filename}")
            if info.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)


def download(cfg, say: Callable[[str], None] = print) -> Path:
    final = model_dir(cfg)
    if installed(cfg):
        return final
    work = home_dir() / "models" / ".download"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    archive = work / "model.zip"
    say(f"Downloading {NAME} (about 36 MB) from alphacephei.com ...")
    with urllib.request.urlopen(URL, timeout=60) as resp, open(archive, "wb") as out:   # https only, official host
        total = 0
        while True:
            block = resp.read(1 << 20)
            if not block:
                break
            total += len(block)
            if total > MAX_DOWNLOAD:
                raise ValueError("the download is far larger than expected")
            out.write(block)
    say("Unpacking ...")
    safe_unpack(archive, work / "unpacked")
    top = work / "unpacked" / NAME
    if not (top / "am" / "final.mdl").exists():
        raise ValueError("the downloaded file is not the expected speech model")
    final.parent.mkdir(parents=True, exist_ok=True)
    if final.exists():
        own = (home_dir() / "models").resolve()
        if own not in final.resolve().parents:
            if any(final.iterdir()):
                raise ValueError(f"{final} already has files in it and is not a Jarvis folder. Choose an empty folder for wake_model.")
        else:
            shutil.rmtree(final, ignore_errors=True)
    shutil.move(str(top), str(final))
    shutil.rmtree(work, ignore_errors=True)
    return final
