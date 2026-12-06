"""Explicit, pinned download for the optional local semantic backend."""

import argparse
from pathlib import Path
import urllib.request


MODEL_ID = "cross-encoder/nli-deberta-v3-small"
REVISION = "fa2804872c3b4bd748f38c0185cc85775361e735"
DEFAULT_DIRECTORY = Path(__file__).resolve().parents[1] / ".models/nli-deberta-v3-small"
FILES = ("config.json", "tokenizer_config.json", "special_tokens_map.json", "added_tokens.json",
         "tokenizer.json", "model.safetensors")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download pinned public NLI weights for local inference (no API key).")
    parser.add_argument("--directory", type=Path, default=DEFAULT_DIRECTORY)
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        destination = args.directory / name
        if destination.exists():
            print(f"Already downloaded: {name}", flush=True)
            continue
        print(f"Downloading {name} ...", flush=True)
        url = f"https://huggingface.co/{MODEL_ID}/resolve/{REVISION}/{name}"
        temporary = destination.with_suffix(destination.suffix + ".part")
        with urllib.request.urlopen(url, timeout=60) as response, temporary.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
        temporary.replace(destination)
        print(f"Saved {name}: {destination.stat().st_size:,} bytes", flush=True)
    print(f"Model ready at {args.directory}")


if __name__ == "__main__":
    main()
