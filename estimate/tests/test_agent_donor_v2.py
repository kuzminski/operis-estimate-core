import json
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path

from estimate.agent_donor_v2 import digest, packet, read_target


def fixture(root):
    db = root / 'donor.sqlite'
    with closing(sqlite3.connect(db)) as con, con:
        con.executescript('''
        CREATE TABLE donor_source(pair_id,sha256,status);
        CREATE TABLE positions(pair_id,position_id,publisher,catalog_type,catalog_no,position_no,description,unit_raw,basis_extra,basis_flag,quantity);
        CREATE TABLE position_rms(pair_id,position_id,rms_ref,type,resource_name,resource_id,resource_unit,norm_nz,np,amount_il);
        CREATE TABLE ath_position_context(pair_id,position_id,source_line,position_modifiers_json,rms_fields_json);
        ''')
        for name, sha, status in [('valid','a'*64,'ATH_ONLY_CANDIDATE'),
                                  ('duplicate1','b'*64,'PAIRED_CANDIDATE'),
                                  ('duplicate2','b'*64,'PAIRED_CANDIDATE'),
                                  ('blocked','c'*64,'REVIEW_DUPLICATE_ATH')]:
            con.execute('INSERT INTO donor_source VALUES(?,?,?)',(name,sha,status))
            con.execute('INSERT INTO positions VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        (name,'10','Synthetic edition','KNR','1','0001-01','install fitting','szt.\t020','','1','3'))
            con.execute('INSERT INTO position_rms VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (name,'10','5','R','labor','1','r-g','2\t0\t2','1','6'))
            links = [dict(rms_ref='5',line=12,fields=[['nz','2\t0\t2'],['np','1']])]
            con.execute('INSERT INTO ath_position_context VALUES(?,?,?,?,?)',(name,'10',8,'[]',json.dumps(links)))
    target = root / 'target.ath'
    target.write_bytes(('[KOSZTORYS ATHENASOFT]\nwf=5\n[POZYCJA]\nid=1\n'
                        'pd=Synthetic edition\tKNR\t1 0001-01\t1\t0001-01\t\t1\n'
                        'na=install fitting\njm=szt.\t020\nob=2\n'
                        '-[RMS 5]\nnz=999\n').encode('cp1250'))
    return db,target


class DonorV2Tests(unittest.TestCase):
    def test_exact_identity_is_only_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target = fixture(Path(tmp))
            before=db.read_bytes()
            result=packet(db,target,digest(before))
            self.assertEqual(result['summary']['missing_with_exact_identity'],1)
            self.assertEqual(result['historical_sources'],1)
            self.assertEqual(result['qualified_norms'],0)
            self.assertEqual(result['rows'][0]['existing_rms'],0)
            candidate=result['rows'][0]['candidates'][0]
            self.assertEqual(candidate['tier'],'EXACT_ID_EDITION_UNIT')
            self.assertEqual(candidate['observation']['pair_id'],'valid')
            self.assertEqual(candidate['observation']['rms'][0]['norm_nz'],'2\t0\t2')
            self.assertEqual(db.read_bytes(),before)

    def test_targeted_prefix_query_is_not_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target=fixture(Path(tmp))
            target.write_bytes(target.read_bytes().replace(b'1 0001-01\t1\t0001-01',b'2 0002-01\t2\t0002-01').replace(b'install fitting',b'unrelated'))
            queries={'1':dict(terms=['inst','fitt'],reason='test alternate wording',unit_raw='szt.\t020')}
            r=packet(db,target,digest(db.read_bytes()),8,queries)
            self.assertEqual(r['rows'][0]['candidates'][0]['tier'],'TARGETED_REVIEW')
            self.assertEqual(r['rows'][0]['exact_basis_count'],0)
            self.assertEqual(r['queries'],queries)
            self.assertEqual(r['qualified_norms'],0)

    def test_query_unknown_position_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target=fixture(Path(tmp))
            with self.assertRaisesRegex(ValueError,'Unknown targeted'):
                packet(db,target,digest(db.read_bytes()),8,{'999':dict(terms=['inst'],reason='test')})

    def test_resource_queries_are_independent_and_match_one_resource(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target=fixture(Path(tmp))
            target.write_bytes(target.read_bytes().replace(b'1 0001-01\t1\t0001-01',b'2 0002-01\t2\t0002-01').replace(b'install fitting',b'unrelated'))
            with closing(sqlite3.connect(db)) as con, con:
                for ref,typ,name,unit in [('6','M','pipe PE DN63','m\t040'),('7','M','elbow PE 90','szt.\t020'),('8','M','pipe auxiliary','%\t147')]:
                    con.execute('INSERT INTO position_rms VALUES(?,?,?,?,?,?,?,?,?,?)',('valid','10',ref,typ,name,ref,unit,'1\t0\t1','1','3'))
                links=[dict(rms_ref=ref,line=12+i,fields=[]) for i,ref in enumerate(('5','6','7','8'))]
                con.execute("UPDATE ath_position_context SET rms_fields_json=? WHERE pair_id='valid'",(json.dumps(links),))
            queries={'1':dict(resources=[
                dict(terms=['lab'],type='R',reason='labor'),
                dict(terms=['pipe','pe','63'],type='M',unit_raw='m\t040',reason='pipe'),
                dict(terms=['pipe','90'],type='M',reason='must not combine two resources'),
                dict(terms=['auxiliary'],type='M',reason='must exclude percentage')])}
            row=packet(db,target,digest(db.read_bytes()),1,queries)['rows'][0]
            self.assertEqual(row['candidates'],[])
            self.assertEqual([x['unique_identity_count'] for x in row['resource_candidates']],[1,1,0,0])
            self.assertEqual(row['resource_candidates'][1]['matches'][0]['rms_ref'],'6')
            self.assertEqual(row['resource_candidates'][0]['matches'][0]['observation']['pair_id'],'valid')

    def test_resource_query_invalid_type(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target=fixture(Path(tmp))
            with self.assertRaisesRegex(ValueError,'Invalid resource type'):
                packet(db,target,digest(db.read_bytes()),queries={'1':dict(resources=[dict(terms=['lab'],reason='test',type='X')])})

    def test_uncatalogued_position_can_witness_resource_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target=fixture(Path(tmp))
            with closing(sqlite3.connect(db)) as con, con:
                con.execute("UPDATE positions SET publisher='',catalog_type='',catalog_no='',position_no='' WHERE pair_id='valid'")
            query={'1':dict(resources=[dict(terms=['lab'],reason='individual identity',type='R')])}
            r=packet(db,target,digest(db.read_bytes()),8,query)
            row=r['rows'][0]
            self.assertEqual(r['candidate_positions'],0)
            self.assertEqual(row['candidates'],[])
            self.assertEqual(row['exact_basis_count'],0)
            self.assertEqual(row['resource_candidates'][0]['unique_identity_count'],1)
            self.assertIn('RESOURCE_IDENTITY_ONLY_NO_CATALOG_BASIS',row['resource_candidates'][0]['matches'][0]['observation']['review_flags'])
            self.assertEqual(r['qualified_norms'],0)

    def test_document_context_uses_full_rank_and_does_not_authorize_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target = fixture(Path(tmp))
            extra = ('[POZYCJA]\nid=2\n'
                     'pd=Synthetic edition\tKNR\t2 0002-01\t2\t0002-01\t\t1\n'
                     'na=lay water pipe\njm=m\t040\nob=4\n')
            target.write_bytes(target.read_bytes()+extra.encode('cp1250'))
            with closing(sqlite3.connect(db)) as con, con:
                for pos,cat,code,desc,unit in [('20','2','0002-01','lay water pipe','m\t040'),
                                               ('30','3','0003-01','survey work','kpl.\t001')]:
                    con.execute('INSERT INTO positions VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        ('valid',pos,'Synthetic edition','KNR',cat,code,desc,unit,'','1','3'))
                    con.execute('INSERT INTO position_rms VALUES(?,?,?,?,?,?,?,?,?,?)',
                        ('valid',pos,'5','R','labor','1','r-g','2\t0\t2','1','6'))
                    con.execute('INSERT INTO ath_position_context VALUES(?,?,?,?,?)',
                        ('valid',pos,int(pos),'[]',json.dumps([dict(rms_ref='5',line=12,fields=[])])))
            sha=digest(db.read_bytes())
            old=packet(db,target,sha,limit=1)
            new=packet(db,target,sha,limit=1,recipe_context=True)
            ctx=new.pop('recipe_context')
            self.assertEqual(new,old)
            self.assertEqual(ctx['target_positions'],2)
            doc=ctx['documents'][0]
            self.assertEqual(doc['source_pair_id'],'valid')
            self.assertEqual(doc['exact_identity_matches'],2)
            self.assertEqual(doc['distinct_donor_positions'],2)
            self.assertEqual(doc['unmatched_historical_positions'][0]['position_id'],'30')
            self.assertEqual(ctx['state'],'RETRIEVAL_ONLY_NOT_SCOPE_OR_NORM_APPROVAL')
            self.assertEqual(new['qualified_norms'],0)

    def test_document_selector_exposes_explicit_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target=fixture(Path(tmp))
            with closing(sqlite3.connect(db)) as con, con:
                con.execute('INSERT INTO donor_source VALUES(?,?,?)',('z-second','d'*64,'ATH_ONLY_CANDIDATE'))
                for table in ('positions','position_rms','ath_position_context'):
                    row=list(con.execute('SELECT * FROM '+table+" WHERE pair_id='valid'").fetchone())
                    row[0]='z-second'
                    con.execute('INSERT INTO '+table+' VALUES('+','.join('?' for _ in row)+')',row)
            sha=digest(db.read_bytes())
            q={'1':dict(terms=['inst'],reason='Review a coherent historical estimate',source_pair_id='z-second')}
            self.assertEqual(packet(db,target,sha,1)['rows'][0]['candidates'][0]['observation']['pair_id'],'valid')
            self.assertEqual(packet(db,target,sha,1,q)['rows'][0]['candidates'][0]['observation']['pair_id'],'z-second')
            q['1']['source_pair_id']='duplicate1'
            with self.assertRaisesRegex(ValueError,'not an eligible document'):
                packet(db,target,sha,1,q)

    def test_digest_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target=fixture(Path(tmp))
            with self.assertRaisesRegex(ValueError,'SHA mismatch'):
                packet(db,target,'0'*64)

    def test_unit_mismatch_not_exact_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target=fixture(Path(tmp))
            target.write_bytes(target.read_bytes().replace(b'szt.\t020',b'm\t040'))
            result=packet(db,target,digest(db.read_bytes()))
            self.assertEqual(result['summary']['missing_with_exact_identity'],0)
            self.assertEqual(result['rows'][0]['candidates'][0]['tier'],'EXACT_ID_REVIEW')

    def test_inconsistent_link_context_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target=fixture(Path(tmp))
            with closing(sqlite3.connect(db)) as con, con:
                con.execute("UPDATE ath_position_context SET rms_fields_json='[]'")
            result=packet(db,target,digest(db.read_bytes()))
            self.assertEqual(result['candidate_positions'],0)

    def test_duplicate_target_position_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,target=fixture(Path(tmp))
            with self.assertRaisesRegex(ValueError,'duplicate'):
                read_target(target.read_bytes()*2)


if __name__ == '__main__':
    unittest.main()
