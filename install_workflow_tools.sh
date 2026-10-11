#!/usr/bin/env bash
set -euo pipefail
task_uv=/home/lab/.local/bin/uv
task_env=/home/lab/.local/opt/rain-model-workflows
task_cache=/home/lab/.cache/rain-model-lab
mkdir -p "$task_cache"
"$task_uv" python install 3.12
if [ ! -x "$task_env/bin/python" ]; then
  "$task_uv" venv --python 3.12 "$task_env"
fi
# Select a CUDA 12.8 PyTorch build rather than implicitly pulling a newer CUDA stack.
"$task_uv" pip install --python "$task_env/bin/python" --index-url https://download.pytorch.org/whl/cu128 torch
"$task_uv" pip freeze --python "$task_env/bin/python" > "$task_cache/torch-cu128-constraints.txt"
"$task_uv" pip install --python "$task_env/bin/python" --constraint "$task_cache/torch-cu128-constraints.txt" docling faster-whisper yt-dlp
"$task_uv" pip freeze --python "$task_env/bin/python" > "$task_cache/workflow-requirements.txt"
"$task_env/bin/python" -c 'import torch, docling, faster_whisper, yt_dlp; print("imports=ok"); print("torch="+torch.__version__); print("torch_cuda="+str(torch.version.cuda)); print("cuda_available="+str(torch.cuda.is_available()))'
