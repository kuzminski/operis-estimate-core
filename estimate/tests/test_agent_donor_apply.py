import json
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from estimate.agent_donor_apply import apply, inspect, digest
from estimate.agent_donor_v2 import packet
from estimate.tests.test_agent_donor_v2 import fixture as db_fixture
from estimate.tests.test_agent_donor_legacy import fixture as legacy_fixture


def fixture(root):
    db,target=db_fixture(root)
    source,o=legacy_fixture(root)
    source.write_bytes(source.read_bytes().replace(b'na=material\n',b'na=material\t0\n').replace(b'id=1\n',b'id=1\t2\n').replace(b'na=auxiliary\n',b'na=auxiliary\t0\n').replace(b'id=2\n',b'id=2\t1\n'))
    o['source_sha256']=digest(source.read_bytes())
    o['rms'][0].update(resource_name='material\t0',resource_id='1\t2')
    o['rms'][1].update(resource_name='auxiliary\t0',resource_id='2\t1')
    with closing(sqlite3.connect(db)) as con, con:
        con.execute('UPDATE donor_source SET sha256=? WHERE pair_id=?',(o['source_sha256'],'valid'))
        con.execute('UPDATE positions SET publisher=?,description=? WHERE pair_id=?',('Edition','install','valid'))
        con.execute('DELETE FROM position_rms WHERE pair_id=?',('valid',))
        for r in o['rms']:
            con.execute('INSERT INTO position_rms VALUES(?,?,?,?,?,?,?,?,?,?)',('valid','10',*[r[k] for k in ('rms_ref','type','resource_name','resource_id','resource_unit','norm_nz','np','amount_il')]))
        links=[dict(rms_ref=r['rms_ref'],line=12+i,fields=[]) for i,r in enumerate(o['rms'])]
        con.execute('UPDATE ath_position_context SET rms_fields_json=? WHERE pair_id=?',(json.dumps(links),'valid'))
    target.write_bytes(b'[KOSZTORYS ATHENASOFT]\r\nwf=5\r\nnan=Trial\r\n\r\n[POZYCJA]\r\nid=1\r\npd=Edition\tKNR\t1 0001-01\t1\t0001-01\t\t1\r\nna=install\r\njm=szt.\t020\r\nob=2\t2\t\t1\r\n\r\n[PRZEDMIAR]\r\nwo=2\t1\t2\r\n\r\n')
    sha=digest(db.read_bytes()); p=root/'packet.json'; p.write_text(json.dumps(packet(db,target,sha)))
    choice=dict(pair_id='valid',donor_position='10',mode='EXACT_OBSERVATION',reason='same fixture',scope_evidence='synthetic',review_note='review needed',scope_complete=True,variant_reviewed=True)
    decisions=root/'decisions.json'; decisions.write_text(json.dumps(dict(packet_sha256=digest(p.read_bytes()),target_sha256=digest(target.read_bytes()),choices={'1':choice})))
    return db,target,sha,p,decisions,root


class ApplyTests(unittest.TestCase):
    def test_quantity_and_percent_topology(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture(Path(tmp)); data,r=apply(*args); masters,positions,_=inspect(data)
            self.assertEqual(r['new_rms_positions'],1)
            self.assertIsNone(r['project_total'])
            self.assertEqual(positions['1']['fields'].get('pd5'),None)
            links=positions['1']['links']; self.assertEqual(links[0][1]['il'],'4')
            self.assertEqual(links[0][1]['np'],'1\t0\t'+links[1][1]['id'])
            self.assertEqual(links[1][1]['il'],'0')
            self.assertEqual(masters[links[0][0]]['ce'].split('\t')[0],'0')

    def test_candidate_limit_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target,_,p,decisions,root=fixture(Path(tmp))
            # Make a second, distinct source eligible; the valid exact-identity
            # donor still ranks first because the second has another edition.
            with closing(sqlite3.connect(db)) as con, con:
                con.execute("UPDATE donor_source SET sha256=? WHERE pair_id='duplicate1'", ('d'*64,))
                con.execute("UPDATE donor_source SET status='REVIEW_DUPLICATE_ATH' WHERE pair_id='duplicate2'")
            sha=digest(db.read_bytes())
            d=json.loads(decisions.read_bytes())
            query={'1':dict(terms=['install'],reason='synthetic targeted query')}
            for queries in (None, {}, query):
                for limit in (1, 2, 8, 50):
                    with self.subTest(limit=limit, queries=queries):
                        saved=packet(db,target,sha,limit,queries)
                        self.assertEqual(saved['candidate_limit'],limit)
                        self.assertEqual(saved['rows'][0]['exact_basis_count'],2)
                        self.assertEqual(len(saved['rows'][0]['candidates']),min(limit,2))
                        self.assertEqual(saved['rows'][0]['candidates'][0]['observation']['pair_id'],'valid')
                        if queries is None:
                            self.assertNotIn('queries',saved)
                        else:
                            self.assertEqual(saved['queries'],queries)
                        p.write_text(json.dumps(saved))
                        d['packet_sha256']=digest(p.read_bytes())
                        decisions.write_text(json.dumps(d))
                        _,report=apply(db,target,sha,p,decisions,root)
                        self.assertEqual(report['new_rms_positions'],1)

    def test_legacy_packet_without_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target,sha,p,decisions,root=fixture(Path(tmp))
            saved=json.loads(p.read_bytes())
            del saved['candidate_limit']
            p.write_text(json.dumps(saved))
            d=json.loads(decisions.read_bytes())
            d['packet_sha256']=digest(p.read_bytes())
            decisions.write_text(json.dumps(d))
            _,report=apply(db,target,sha,p,decisions,root)
            self.assertEqual(report['new_rms_positions'],1)

    def test_scenario_material_total_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture(Path(tmp)); p=args[4]; d=json.loads(p.read_bytes())
            c=d['choices']['1']; c.update(mode='SCENARIO_ANALOGY',scope_complete=False,material_total_overrides={'5':dict(total='1',evidence='one fitting in synthetic BOQ')});p.write_text(json.dumps(d))
            data,r=apply(*args); _,positions,_=inspect(data)
            self.assertEqual(positions['1']['links'][0][1]['il'],'1,0')
            self.assertEqual(r['trace'][0]['resources'][0]['original_unit_norm'],'2')
            self.assertEqual(r['trace'][0]['resources'][0]['unit_norm'],'0.5')
            self.assertEqual(r['new_scope_complete_declared'],0)

    def test_percent_override_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture(Path(tmp)); p=args[4]; d=json.loads(p.read_bytes())
            d['choices']['1'].update(mode='SCENARIO_ANALOGY',scope_complete=False,material_total_overrides={'6':dict(total='1',evidence='invalid')});p.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'absolute material'):apply(*args)

    def test_tampered_packet(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture(Path(tmp)); p=args[3]; d=json.loads(p.read_bytes());d['qualified_norms']=1;p.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'fresh database'):apply(*args)

    def test_incomplete_exact_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture(Path(tmp)); p=args[4];d=json.loads(p.read_bytes());d['choices']['1']['scope_complete']=False;p.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'complete declared scope'):apply(*args)

    def test_priced_target_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture(Path(tmp));p=args[1];p.write_bytes(p.read_bytes().replace(b'wf=5',b'wf=5\r\nwk=5'))
            with self.assertRaisesRegex(ValueError,'Priced'):apply(*args)

    def test_original_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture(Path(tmp));(Path(tmp)/'synthetic.ath').unlink()
            with self.assertRaisesRegex(ValueError,'Original donor'):apply(*args)

if __name__=='__main__':unittest.main()
