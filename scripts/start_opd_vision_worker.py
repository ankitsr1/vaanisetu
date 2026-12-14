"""Serve installed vision weights for the lifetime of one Windows backend."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

# Higher visual budgets are opt-in for independent benchmarks. The local
# reader looped on sparse handwriting at 1600 tokens during evaluation.
IMAGE_TOKEN_LIMIT = 1600 if os.getenv("VAANISETU_OPD_HIGH_DETAIL") == "1" else 768


def start_worker(owner_pid: int) -> None:
    if sys.platform != "win32" or not os.getenv("VAANISETU_OPD_READER_KEY"):
        return
    import _winapi

    root = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama/models")
    manifest = root / "manifests/registry.ollama.ai/library/qwen3-vl/4b-instruct"
    lib = Path(os.environ["LOCALAPPDATA"]) / "Programs/Ollama/lib/ollama"
    binary = lib / "llama-server.exe"
    cuda = next(
        (p for p in (lib / "cuda_v13", lib / "cuda_v12") if (p / "ggml-cuda.dll").is_file()), None
    )
    if not binary.is_file() or cuda is None or not manifest.is_file():
        return
    blobs = {}
    for layer in json.loads(manifest.read_bytes())["layers"]:
        digest = layer["digest"]
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError("Invalid installed model digest")
        path = root / "blobs" / digest.replace(":", "-")
        if path.stat().st_size != layer["size"]:
            raise ValueError("Incomplete installed model")
        blobs[layer["mediaType"].split(".")[-1]] = str(path)
    args = [
        str(binary),
        "--model",
        blobs["model"],
        "--mmproj",
        blobs["projector"],
        "--mmproj-offload",
        "--gpu-layers",
        "99",
        "--host",
        "127.0.0.1",
        "--port",
        "11436",
        "--offline",
        "--no-ui",
        "--log-disable",
        "-np",
        "1",
        "-c",
        "4096",
        "--image-min-tokens",
        "64",
        "--image-max-tokens",
        str(IMAGE_TOKEN_LIMIT),
        "--flash-attn",
        "on",
        "--alias",
        os.environ["VAANISETU_OPD_READER_ID"],
    ]
    env = dict(
        os.environ,
        LLAMA_API_KEY=os.environ["VAANISETU_OPD_READER_KEY"],
        GGML_BACKEND_PATH=str(cuda / "ggml-cuda.dll"),
        PATH=str(cuda) + os.pathsep + str(lib) + os.pathsep + os.environ["PATH"],
    )
    owner = _winapi.OpenProcess(0x00100000, False, owner_pid)
    try:
        with subprocess.Popen(
            args,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000,
        ) as worker:
            try:
                while worker.poll() is None and _winapi.WaitForSingleObject(owner, 1000) == 258:
                    continue
            finally:
                if worker.poll() is None:
                    worker.terminate()
    finally:
        _winapi.CloseHandle(owner)


if __name__ == "__main__":
    start_worker(int(sys.argv[1]))
