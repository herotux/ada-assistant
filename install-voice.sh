#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
echo "[1/5] Installing system dependencies..."
sudo apt-get update
sudo apt-get install -y build-essential curl git gzip alsa-utils
echo "[2/5] Checking Rust toolchain..."
if ! command -v cargo >/dev/null 2>&1 || ! cargo --version | grep -Eq '1\.(8[5-9]|[9][0-9])|[2-9]\.'; then
  echo "Installing current stable Rust with rustup..."
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
  source "$HOME/.cargo/env"
fi
echo "[3/5] Fetching TinyASR source..."
if [ ! -d third_party/tinyasr/.git ]; then
  mkdir -p third_party
  git clone --depth 1 https://github.com/dkaraush/tinyasr.git third_party/tinyasr
else
  git -C third_party/tinyasr pull --ff-only
fi
echo "[4/5] Downloading Persian model and VAD..."
mkdir -p models build
curl -fL --retry 3 https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/fa.tzf.gz -o models/fa.tzf.gz
curl -fL --retry 3 https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/silero_vad.onnx.gz -o models/silero_vad.onnx.gz
gzip -df models/fa.tzf.gz
gzip -df models/silero_vad.onnx.gz
echo "[5/5] Building native recognizer (this can take a while on Pi 4)..."
cargo build --manifest-path third_party/tinyasr/Cargo.toml --release --features c-api
cc -O3 -I third_party/tinyasr/include voice/recognize.c third_party/tinyasr/target/release/libtinyasr.a -ldl -lpthread -lm -o build/ada-recognize
chmod +x voice.py
echo "Voice setup complete. Run: python3 voice.py"
