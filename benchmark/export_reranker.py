"""Export the trained line reranker (benchmark_runs/reranker_mlp.pt) to NumPy for the app.

    python -m benchmark.export_reranker            # writes src/line_reranker.npz

Reads the PyTorch checkpoint without PyTorch (it is a zip of a pickle plus raw float32 storages),
so it also runs in the app's environment.
"""

from __future__ import annotations

import argparse
import pickle
import zipfile
from pathlib import Path

import numpy as np


def load_checkpoint(path):
    archive = zipfile.ZipFile(path)
    prefix = archive.namelist()[0].split("/")[0]

    def storage(key):
        return np.frombuffer(archive.read(f"{prefix}/data/{key}"), dtype="<f4")

    def rebuild(stored, offset, size, stride, *_):
        flat = stored[offset:offset + int(np.prod(size)) if size else offset + 1]
        return flat.reshape(size) if size else flat.reshape(())

    class Unpickler(pickle.Unpickler):
        def find_class(self, module, name):
            if (module, name) == ("torch._utils", "_rebuild_tensor_v2"):
                return rebuild
            if module == "torch" and name.endswith("Storage"):
                return name
            if (module, name) == ("collections", "OrderedDict"):
                import collections
                return collections.OrderedDict
            raise pickle.UnpicklingError(f"unexpected {module}.{name}")

        def persistent_load(self, pid):
            kind, dtype, key, _location, _numel = pid
            assert kind == "storage" and dtype == "FloatStorage", pid
            return storage(key)

    return Unpickler(archive.open(f"{prefix}/data.pkl")).load()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", default="benchmark_runs/reranker_mlp.pt")
    parser.add_argument("--out", default="src/line_reranker.npz")
    args = parser.parse_args()
    ckpt = load_checkpoint(args.checkpoint)
    state = ckpt["state"]
    linear = sorted({k.rsplit(".", 1)[0] for k in state}, key=lambda k: int(k.split(".")[1]))
    arrays = {"mean": ckpt["mean"], "std": ckpt["std"]}
    for i, name in enumerate(linear):
        arrays[f"w{i}"], arrays[f"b{i}"] = state[f"{name}.weight"], state[f"{name}.bias"]
    np.savez(args.out, **{k: np.asarray(v, np.float32) for k, v in arrays.items()})
    print(args.out, {k: v.shape for k, v in arrays.items()}, "config", ckpt.get("config"),
          "features", len(ckpt.get("features", [])))


if __name__ == "__main__":
    main()
