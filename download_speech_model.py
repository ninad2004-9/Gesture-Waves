"""Download the offline speech model (~57 MB) into models/speech-en."""
import tarfile
import tempfile
import urllib.request
from pathlib import Path

NAME = "sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{NAME}.tar.bz2"
TARGET = Path(__file__).resolve().parent / "models" / "speech-en"
FILES = ("encoder.onnx", "decoder.onnx", "joiner.onnx", "tokens.txt")


def main():
    if all((TARGET / name).exists() for name in FILES):
        print(f"Already present: {TARGET}")
        return
    TARGET.mkdir(parents=True, exist_ok=True)
    print("Downloading the speech model...")
    with tempfile.TemporaryDirectory() as folder:
        archive = Path(folder) / "model.tar.bz2"
        urllib.request.urlretrieve(URL, archive)
        with tarfile.open(archive) as tar:
            for name in FILES:
                (TARGET / name).write_bytes(tar.extractfile(f"{NAME}/{name}").read())
    print(f"Ready: {TARGET}")


if __name__ == "__main__":
    main()
