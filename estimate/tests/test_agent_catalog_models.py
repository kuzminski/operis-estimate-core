import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from estimate.agent_catalog_models import build, DenseIndex


class FakeEncoder:
    def get_sentence_embedding_dimension(self):
        return 2

    def encode(self,texts,**kwargs):
        return np.array([[1.,0.] if "alpha" in s else [0.,1.] for s in texts],dtype=np.float32)


class ModelSidecarTest(unittest.TestCase):
    def test_build_retrieve_and_hash_binding(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root);index=p/"index.db";model=p/"model";model.mkdir()
            (model/"fixture.txt").write_text("synthetic model")
            permit=p/"permit.json"
            permission=dict(catalog_sha256="a"*64,units_sha256="b"*64,license_basis="synthetic",
                            permitted_use="test",matching=True,export=True)
            permit.write_text(json.dumps(permission))
            with sqlite3.connect(index) as db:
                db.executescript("CREATE TABLE meta(value TEXT);"
                    "CREATE TABLE entries(id,code,edition,description,raw_unit,unit_key);"
                    "INSERT INTO entries VALUES ('a','synthetic','test','alpha','m','m');"
                    "INSERT INTO entries VALUES ('b','synthetic','test','beta','m','m');"
                    "INSERT INTO entries VALUES ('c','synthetic','test','alpha','szt','szt');")
                db.execute("INSERT INTO meta VALUES (?)",(json.dumps(dict(schema=1,
                    catalog_sha256="a"*64,units_sha256="b"*64,permission=permission)),))
            with patch("estimate.agent_catalog_models.encoder",return_value=FakeEncoder()):
                out=p/"dense";build(index,permit,model,out,batch=2)
                dense=DenseIndex(out,index,model,permission=permit)
                self.assertEqual(dense.search("alpha",["m"]),["a","b"])
                self.assertEqual(dense.search("alpha",["szt"]),["c"])
                self.assertEqual(dense.search("alpha",["kg"]),[])
                (out/"ids.json").write_text("{}")
                with self.assertRaises(ValueError):DenseIndex(out,index,model,permission=permit)
                bad=p/"bad.json";bad.write_text(json.dumps(dict(permission,matching=False)))
                with self.assertRaises(ValueError):build(index,bad,model,p/"not-created")
                self.assertFalse((p/"not-created").exists())
