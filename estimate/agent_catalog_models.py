"""Optional local semantic models and private, hash-bound embedding sidecar.

Install numpy and sentence-transformers in a separate environment. Explicit
local model directories only; no downloads or remote model code. E5 mode adds
query/passage prefixes; plain mode leaves the text unchanged.
"""
import argparse
import hashlib
import json
import math
import shutil
from contextlib import closing
from pathlib import Path
from estimate import agent_core as core
from estimate import agent_draft as draft


def fingerprint(path):
    path = Path(path).resolve(strict=True)
    if not path.is_dir():
        raise ValueError("Use an existing local model directory")
    h = hashlib.sha256()
    files = sorted(x for x in path.rglob("*") if x.is_file())
    if not files:
        raise ValueError("Empty model directory")
    for p in files:
        h.update(str(p.relative_to(path)).encode("utf-8") + b"\0")
        h.update(bytes.fromhex(core.digest(p)))
    return h.hexdigest()


def encoder(path, device):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(str(Path(path).resolve(strict=True)), device=device,
                               local_files_only=True, trust_remote_code=False)


def encode(model, texts, mode, query=False):
    import numpy as np
    if mode not in ("e5", "plain"):
        raise ValueError("Unknown embedding prefix mode")
    prefix = ("query: " if query else "passage: ") if mode == "e5" else ""
    values = np.asarray(model.encode([prefix+x for x in texts], normalize_embeddings=True,
                                     convert_to_numpy=True, show_progress_bar=False), dtype=np.float32)
    if values.ndim != 2 or len(values) != len(texts) or not np.isfinite(values).all():
        raise ValueError("Invalid embedding output")
    if not np.allclose(np.linalg.norm(values, axis=1), 1.0, atol=1e-3):
        raise ValueError("Embedding rows must be normalized")
    return values


def build(index, permission, model_path, output, mode="e5", device="cpu", batch=128):
    import numpy as np
    from estimate.agent_catalog_hybrid import candidate_text
    if not 1 <= batch <= 1024:
        raise ValueError("Batch must be 1..1024")
    index_hash, model_hash = core.digest(index), fingerprint(model_path)
    # Check permission before reading any catalog descriptions.
    with closing(core.ro(index)) as db:
        draft.open_meta(db, permission)
        model = encoder(model_path, device)
        dim = int(model.get_sentence_embedding_dimension())
        count = db.execute("SELECT count(*) FROM entries").fetchone()[0]
        if not count or dim <= 0:
            raise ValueError("Empty index or invalid embedding dimension")
        output = Path(output)
        output.mkdir(exist_ok=False)
        try:
            ids, units = [], []
            matrix = np.lib.format.open_memmap(output/"vectors.npy", mode="w+", dtype=np.float32,
                                               shape=(count, dim))
            cursor = db.execute("SELECT id,code,edition,description,raw_unit,unit_key FROM entries ORDER BY id")
            start = 0
            while rows := cursor.fetchmany(batch):
                values = encode(model, [candidate_text(dict(x)) for x in rows], mode)
                matrix[start:start+len(rows)] = values
                ids.extend(x["id"] for x in rows)
                units.extend(x["unit_key"] for x in rows)
                start += len(rows)
            matrix.flush()
            del matrix
            if start != count or len(set(ids)) != count:
                raise ValueError("Index identity changed")
            draft.write_json(output/"ids.json", dict(ids=ids, units=units))
            if core.digest(index) != index_hash or fingerprint(model_path) != model_hash:
                raise ValueError("Index or model changed while building embeddings")
            manifest = dict(schema=1, index_sha256=index_hash, model_sha256=model_hash,
                            rows=count, dimensions=dim, mode=mode,
                            vectors_sha256=core.digest(output/"vectors.npy"),
                            ids_sha256=core.digest(output/"ids.json"))
            draft.write_json(output/"manifest.json", manifest)
            return manifest
        except BaseException:
            shutil.rmtree(output)
            raise


class DenseIndex:
    def __init__(self, sidecar, index, model_path, device="cpu", *, permission):
        import numpy as np
        sidecar = Path(sidecar)
        self.manifest = draft.read_json(sidecar/"manifest.json")
        m = self.manifest
        self.index_sha256 = core.digest(index)
        if (m.get("schema") != 1 or m.get("index_sha256") != self.index_sha256
            or m.get("model_sha256") != fingerprint(model_path)
            or m.get("vectors_sha256") != core.digest(sidecar/"vectors.npy")
            or m.get("ids_sha256") != core.digest(sidecar/"ids.json")
            or m.get("mode") not in ("e5", "plain")):
            raise ValueError("Dense sidecar/index/model identity mismatch")
        records = draft.read_json(sidecar/"ids.json")
        self.ids, self.units = records["ids"], records["units"]
        self.vectors = np.load(sidecar/"vectors.npy", mmap_mode="r", allow_pickle=False)
        if (len(self.ids) != m["rows"] or len(self.units) != len(self.ids)
            or len(set(self.ids)) != len(self.ids)
            or self.vectors.shape != (m["rows"], m["dimensions"])
            or self.vectors.dtype != np.float32):
            raise ValueError("Dense sidecar shape/identity mismatch")
        # A self-consistent manifest is not proof of correct ID ordering.
        with closing(core.ro(index)) as db:
            draft.open_meta(db, permission)
            actual = db.execute("SELECT id,unit_key FROM entries ORDER BY id")
            for i, row in enumerate(actual):
                if i >= len(self.ids) or (row["id"],row["unit_key"]) != (self.ids[i],self.units[i]):
                    raise ValueError("Dense sidecar record identity/order mismatch")
            if db.execute("SELECT count(*) FROM entries").fetchone()[0] != len(self.ids):
                raise ValueError("Dense sidecar row count mismatch")
        self.model = encoder(model_path, device)

    def search(self, text, units, k=80):
        import numpy as np
        vector = encode(self.model, [text], self.manifest["mode"], query=True)[0]
        if len(vector) != self.vectors.shape[1]:
            raise ValueError("Query embedding dimension mismatch")
        allowed = set(units)
        rows = [i for i, u in enumerate(self.units) if u in allowed]
        results = []
        for start in range(0, len(rows), 8192):
            subset = rows[start:start+8192]
            scores = self.vectors[subset] @ vector
            if not np.isfinite(scores).all():
                raise ValueError("Invalid stored embeddings")
            results.extend((float(score), self.ids[i]) for i, score in zip(subset,scores))
        return [ident for _, ident in sorted(results, key=lambda x: (-x[0],x[1]))[:k]]


class Reranker:
    def __init__(self, model_path, device="cpu"):
        from sentence_transformers import CrossEncoder
        self.fingerprint = fingerprint(model_path)
        self.model = CrossEncoder(str(Path(model_path).resolve(strict=True)), device=device,
                                  local_files_only=True, trust_remote_code=False)

    def score(self, query, candidates):
        import numpy as np
        scores = np.asarray(self.model.predict([(query, x) for x in candidates],
                                               show_progress_bar=False))
        if scores.ndim != 1 or not np.isfinite(scores).all():
            raise ValueError("Cross-encoder must return one finite ranking score per pair")
        return scores.tolist()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("index", "permission", "model", "output"):
        p.add_argument("--"+name, type=Path, required=True)
    p.add_argument("--mode", choices=("e5","plain"), default="e5")
    p.add_argument("--device", default="cpu")
    p.add_argument("--batch", type=int, default=128)
    a = p.parse_args()
    print(json.dumps(build(a.index,a.permission,a.model,a.output,a.mode,a.device,a.batch)))


if __name__ == "__main__":
    main()
