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
    def test_dbf_and_donor_mixed_individual(self):
        import struct, zipfile
        def table(fields, records):
            h=33+32*len(fields); width=1+sum(n for _,n in fields)
            b=bytearray(h); b[0]=3; struct.pack_into('<IHH',b,4,len(records),h,width)
            for i,(name,n) in enumerate(fields):
                o=32+32*i; b[o:o+len(name)]=name.encode(); b[o+11]=67; b[o+16]=n
            b[-1]=13
            for record in records:
                b.extend(b' ')
                for name,n in fields:b.extend(record.get(name,'').encode('cp852').ljust(n))
            return bytes(b)+b'\x1a'
        with tempfile.TemporaryDirectory() as tmp:
            db,target,sha,p,d,root=fixture(Path(tmp))
            z=root/'prices.zip'
            f=[('SYM_ETO',7),('JM',3),('NAZWA',80),('SR',10)]
            with zipfile.ZipFile(z,'w') as archive:
                archive.writestr('1kw2026/CM126.dbf',table(f,[
                    dict(SYM_ETO='100',JM='020',NAZWA='Zawór zwrotny fi 50 mm',SR='12.34'),
                    dict(SYM_ETO='101',JM='020',NAZWA='Zawór zwrotny fi 150 mm',SR='23.45')]))
                for prefix in ('CS','ROB','CP'):
                    archive.writestr('1kw2026/'+prefix+'126.dbf',table(f,[]))
            config=dict(archive_sha256=digest(z.read_bytes()),folder='1kw2026',period_suffix='126',
                queries={'1':[dict(description='Zawór zwrotny fi 50 mm',terms=['zawor','zwrotn','50'],type='M',reason='synthetic fitting')]})
            saved=packet(db,target,sha,price_archive=z,price_config=config)
            matches=saved['price_resources']['positions']['1'][0]['matches']
            self.assertEqual(len(matches),1)
            p.write_text(json.dumps(saved))
            price=dict(price_locator=matches[0]['row']['locator'],unit_norm='1',calculation='one per piece',evidence='synthetic BOQ')
            historical=dict(pair_id='valid',donor_position='10',rms_ref='5',unit_norm='0.5',calculation='synthetic accessory',evidence='synthetic BOQ')
            choice=dict(mode='INDIVIDUAL_SCENARIO',reason='mixed resources',scope_evidence='synthetic BOQ',review_note='synthetic',variant_reviewed=True,scope_complete=True,individual_resources=[price,historical])
            d.write_text(json.dumps(dict(packet_sha256=digest(p.read_bytes()),target_sha256=digest(target.read_bytes()),choices={'1':choice})))
            data,r=apply(db,target,sha,p,d,root,price_archive=z)
            masters,positions,_=inspect(data)
            self.assertEqual(len(positions['1']['links']),2)
            self.assertEqual(r['trace'][0]['resources'][0]['identity_provenance']['row']['price'],'12.34')
            self.assertEqual(r['trace'][0]['resources'][0]['identity_provenance']['archive_sha256'],config['archive_sha256'])
            self.assertEqual(r['new_scope_complete_declared'],1)
            self.assertFalse(r['prices_included'])
            # Same archive bytes required, even if appended bytes do not affect DBF.
            z.write_bytes(z.read_bytes()+b'x')
            with self.assertRaisesRegex(ValueError,'archive SHA mismatch'):
                apply(db,target,sha,p,d,root,price_archive=z)

    def test_dbf_rating_constraints(self):
        from estimate.agent_price_resources import ratings_compatible
        self.assertTrue(ratings_compatible("Rura DN90 PN16 SDR11","Rura DN90 PN 16 SDR 11"))
        self.assertFalse(ratings_compatible("Rura DN90 PN16 SDR11","Rura DN90 PN11 SDR16"))
        self.assertFalse(ratings_compatible("Rura DN90 PN16","Rura DN90 16 mm"))
        self.assertFalse(ratings_compatible("Rura SN8","Rura SN4"))
        self.assertFalse(ratings_compatible("Rura PN10 PN16","Rura PN16"))
        self.assertTrue(ratings_compatible("Rura DN90","Rura DN90 PN16"))
        self.assertTrue(ratings_compatible("Rura SDR13,6","Rura SDR13.60"))

    def test_wf5_source_end_to_end_and_resource_query(self):
        from estimate.tests.test_agent_donor_legacy import wf5_fixture
        with tempfile.TemporaryDirectory() as tmp:
            db,target,sha,p,d,root=fixture(Path(tmp))
            source,o=wf5_fixture(root,effective=True)
            with closing(sqlite3.connect(db)) as con,con:
                con.execute("UPDATE donor_source SET sha256=? WHERE pair_id='valid'",(o['source_sha256'],))
                con.execute("UPDATE positions SET quantity=? WHERE pair_id='valid'",(o['quantity'],))
                con.execute("DELETE FROM position_rms WHERE pair_id='valid'")
                for r in o['rms']:
                    con.execute("INSERT INTO position_rms VALUES(?,?,?,?,?,?,?,?,?,?)",
                        ('valid','10',*[r[k] for k in ('rms_ref','type','resource_name','resource_id','resource_unit','norm_nz','np','amount_il')]))
                con.execute("UPDATE ath_position_context SET rms_fields_json=? WHERE pair_id='valid'",(json.dumps(o['link_evidence']),))
            sha=digest(db.read_bytes())
            saved=packet(db,target,sha,queries={'1':dict(resources=[dict(terms=['material'],type='M',reason='synthetic')])})
            p.write_text(json.dumps(saved))
            choices=json.loads(d.read_bytes());choices['packet_sha256']=digest(p.read_bytes())
            d.write_text(json.dumps(choices))
            with self.assertRaisesRegex(ValueError,'explicit scenario'):apply(db,target,sha,p,d,root)
            choices['choices']['1'].update(mode='SCENARIO_ANALOGY',effective_norms_reason='Comparable synthetic coefficient')
            d.write_text(json.dumps(choices))
            data,r=apply(db,target,sha,p,d,root)
            m,pos,_=inspect(data)
            self.assertEqual(len(pos['1']['links']),2)
            self.assertEqual(pos['1']['links'][0][1]['il'],'6')
            self.assertEqual(r['trace'][0]['source_format'],'5')
            self.assertEqual(r['trace'][0]['resources'][0]['unit_norm'],'3')
            self.assertEqual(r['trace'][0]['resources'][0]['original_unit_norm'],'2')
            groups=saved['rows'][0]['resource_candidates']
            self.assertTrue(any(x['observation']['source_sha256']==o['source_sha256'] for x in groups[0]['matches']))
            choices['choices']['1']=dict(mode='INDIVIDUAL_SCENARIO',reason='synthetic identity only',
                scope_evidence='synthetic',review_note='synthetic',variant_reviewed=True,scope_complete=True,
                individual_resources=[dict(pair_id='valid',donor_position='10',rms_ref='5',unit_norm='1',
                    calculation='one per piece',evidence='synthetic BOQ')])
            d.write_text(json.dumps(choices))
            data,r=apply(db,target,sha,p,d,root)
            self.assertEqual(inspect(data)[1]['1']['links'][0][1]['il'],'2')
            self.assertEqual(r['trace'][0]['resources'][0]['identity_provenance']['source_format'],'5')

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

    def test_fixed_material_variant_with_explicit_totals_and_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target,_,p,decisions,root=fixture(Path(tmp))
            source=root/'synthetic.ath'
            raw=source.read_bytes().replace(b'[RMS ZEST 6]',b'[RMS ZEST 7]\nty=M\nna=other material\t0\nid=7\t2\njm=szt.\t020\n[RMS ZEST 6]')
            raw=raw.replace(b'nz=2\t0\t2\nnp=1\nwa=100\nil=6',b'nz=6\t1\t6\nnp=1\nwa=100\nil=6\n[RMS 7]\nnz=5\t1\t5\nnp=1\nwa=50\nil=5')
            raw=raw.replace(b'wa=2\nil=2',b'wa=3\nil=3')
            source.write_bytes(raw)
            with closing(sqlite3.connect(db)) as con, con:
                con.execute("UPDATE donor_source SET sha256=? WHERE pair_id='valid'",(digest(raw),))
                con.execute("UPDATE position_rms SET norm_nz='6'||char(9)||'1'||char(9)||'6' WHERE pair_id='valid' AND rms_ref='5'")
                con.execute("UPDATE position_rms SET amount_il='3' WHERE pair_id='valid' AND rms_ref='6'")
                # Keep the database order identical to the original source.
                percent=con.execute("SELECT * FROM position_rms WHERE pair_id='valid' AND rms_ref='6'").fetchone()
                con.execute("DELETE FROM position_rms WHERE pair_id='valid' AND rms_ref='6'")
                con.execute("INSERT INTO position_rms VALUES(?,?,?,?,?,?,?,?,?,?)",('valid','10','7','M','other material\t0','7\t2','szt.\t020','5\t1\t5','1','5'))
                con.execute("INSERT INTO position_rms VALUES(?,?,?,?,?,?,?,?,?,?)",percent)
                links=[dict(rms_ref=ref,line=i,fields=[]) for i,ref in enumerate(('5','7','6'),1)]
                con.execute("UPDATE ath_position_context SET rms_fields_json=? WHERE pair_id='valid'",(json.dumps(links),))
            sha=digest(db.read_bytes())
            p.write_text(json.dumps(packet(db,target,sha)))
            d=json.loads(decisions.read_bytes());d['packet_sha256']=digest(p.read_bytes())
            c=d['choices']['1']
            decisions.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'Nonneutral'):apply(db,target,sha,p,decisions,root)
            c.update(mode='SCENARIO_ANALOGY',scope_complete=False,material_total_overrides={'5':dict(total='1',evidence='BOQ count')})
            decisions.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'Fixed historical'):apply(db,target,sha,p,decisions,root)
            c['material_exclusions']={'7':'Not in the current operation'}
            decisions.write_text(json.dumps(d))
            data,r=apply(db,target,sha,p,decisions,root)
            _,positions,_=inspect(data)
            self.assertEqual(len(positions['1']['links']),2)
            self.assertEqual(positions['1']['links'][0][1]['il'],'1,0')
            self.assertEqual(r['trace'][0]['resources'][0]['historical_fixed_total'],'6')
            self.assertEqual(r['trace'][0]['resources'][1]['base_refs'],['5'])
            self.assertEqual(r['trace'][0]['excluded_materials'][0]['resource']['ref'],'7')
            masters,positions,_=inspect(data)
            self.assertNotIn('other material\t0\t',[m['na'] for m in masters.values()])
            self.assertEqual(positions['1']['links'][0][1]['np'],'1\t0\t'+positions['1']['links'][1][1]['id'])
            c['material_exclusions']={'5':'Excluded','7':'Excluded'}
            c['material_total_overrides']={}
            decisions.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'empty percentage base'):apply(db,target,sha,p,decisions,root)
            c['material_exclusions']=None
            decisions.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'Invalid material decisions'):apply(db,target,sha,p,decisions,root)

    def test_cross_donor_material_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target,_,p,decisions,root=fixture(Path(tmp))
            original=root/'synthetic.ath'; other=root/'other.ath'
            raw=original.read_bytes().replace(b'na=material\t0',b'na=other variant\t0').replace(b'id=1\t2',b'id=8\t2')
            other.write_bytes(raw)
            with closing(sqlite3.connect(db)) as con,con:
                con.execute("INSERT INTO donor_source VALUES(?,?,?)",('replacement',digest(raw),'ATH_ONLY_CANDIDATE'))
                con.execute("INSERT INTO positions SELECT 'replacement',position_id,publisher,catalog_type,catalog_no,position_no,description,unit_raw,basis_extra,basis_flag,quantity FROM positions WHERE pair_id='valid'")
                con.execute("INSERT INTO position_rms SELECT 'replacement',position_id,rms_ref,type,resource_name,resource_id,resource_unit,norm_nz,np,amount_il FROM position_rms WHERE pair_id='valid'")
                con.execute("UPDATE position_rms SET resource_name=?,resource_id=? WHERE pair_id='replacement' AND rms_ref='5'",('other variant\t0','8\t2'))
                con.execute("INSERT INTO ath_position_context SELECT 'replacement',position_id,source_line,position_modifiers_json,rms_fields_json FROM ath_position_context WHERE pair_id='valid'")
            sha=digest(db.read_bytes()); p.write_text(json.dumps(packet(db,target,sha)))
            d=json.loads(decisions.read_bytes()); d['packet_sha256']=digest(p.read_bytes())
            c=d['choices']['1'];c.update(mode='SCENARIO_ANALOGY',scope_complete=False,material_replacements={
                '5':dict(pair_id='replacement',donor_position='10',rms_ref='5',evidence='different verified variant')})
            decisions.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'explicit new material total'):apply(db,target,sha,p,decisions,root)
            c['material_total_overrides']={'5':dict(total='2',evidence='BOQ')}
            decisions.write_text(json.dumps(d))
            data,r=apply(db,target,sha,p,decisions,root)
            masters,positions,_=inspect(data);link=positions['1']['links'][0]
            self.assertEqual(masters[link[0]]['na'],'other variant\t0\t')
            self.assertEqual(link[1]['il'],'2')
            self.assertEqual(r['trace'][0]['resources'][0]['material_replacement']['source_sha256'],digest(raw))
            self.assertEqual(r['trace'][0]['resources'][0]['original_material_identity']['name'],'material\t0')
            c['material_replacements']['5']['rms_ref']='6'
            decisions.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'physical material'):apply(db,target,sha,p,decisions,root)

    def test_bedding_volume_to_length_preserves_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target,_,p,decisions,root=fixture(Path(tmp))
            source=root/'synthetic.ath'
            raw=source.read_bytes().replace(b'na=install\n',b'na=podsypka\n').replace(b'ob=3\njm=szt.\t020',b'ob=3\njm=m3\t060')
            source.write_bytes(raw)
            target.write_bytes(target.read_bytes().replace(b'na=install\r\njm=szt.\t020',b'na=piasek\r\njm=m\t040'))
            with closing(sqlite3.connect(db)) as con,con:
                con.execute("UPDATE donor_source SET sha256=? WHERE pair_id='valid'",(digest(raw),))
                con.execute("UPDATE positions SET description='podsypka',unit_raw=? WHERE pair_id='valid'",('m3\t060',))
            sha=digest(db.read_bytes());p.write_text(json.dumps(packet(db,target,sha)))
            d=json.loads(decisions.read_bytes());d.update(packet_sha256=digest(p.read_bytes()),target_sha256=digest(target.read_bytes()))
            c=d['choices']['1'];c.update(mode='SCENARIO_ANALOGY',scope_complete=False,
                unit_conversion={'from':'m3\t060','to':'m\t040','factor':'0.08',
                  'kind':'BEDDING_VOLUME_PER_LENGTH','target_volume_m3':'0.16',
                  'evidence':'scenario','geometry_evidence':'synthetic geometry'})
            decisions.write_text(json.dumps(d))
            result,r=apply(db,target,sha,p,decisions,root)
            _,positions,_=inspect(result)
            self.assertEqual(positions['1']['fields']['ob'],'2\t2\t\t1')
            self.assertEqual(positions['1']['links'][0][1]['il'],'0,32')
            self.assertEqual(r['trace'][0]['resources'][0]['original_unit_norm'],'2')
            c['unit_conversion']['target_volume_m3']='0.17';decisions.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'does not reconcile'):apply(db,target,sha,p,decisions,root)
            c['unit_conversion']['target_volume_m3']='0.16'
            target.write_bytes(target.read_bytes().replace(b'na=piasek',b'na=armatura'))
            p.write_text(json.dumps(packet(db,target,sha)))
            d.update(packet_sha256=digest(p.read_bytes()),target_sha256=digest(target.read_bytes()))
            decisions.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'restricted to bedding'):apply(db,target,sha,p,decisions,root)

    def test_individual_scenario_uses_explicit_norm_not_donor_norm(self):
        with tempfile.TemporaryDirectory() as tmp:
            args=fixture(Path(tmp)); p=args[4]; d=json.loads(p.read_bytes())
            spec=dict(pair_id='valid',donor_position='10',rms_ref='5',unit_norm='0.75',
                calculation='1.5 units / 2 work units',evidence='synthetic source quantity')
            d['choices']['1']=dict(mode='INDIVIDUAL_SCENARIO',scope_complete=False,
                variant_reviewed=True,reason='individual operation',scope_evidence='synthetic BOQ',
                review_note='scenario',individual_resources=[spec])
            p.write_text(json.dumps(d))
            data,r=apply(*args); masters,positions,_=inspect(data)
            self.assertEqual(len(positions['1']['links']),1)
            ref,link=positions['1']['links'][0]
            self.assertEqual(link['il'],'1,50')
            self.assertEqual(masters[ref]['na'],'material\t0\t')
            self.assertEqual(r['modes'],{'INDIVIDUAL_SCENARIO':1})
            self.assertEqual(r['trace'][0]['resources'][0]['norm_origin'],'AGENT_INDIVIDUAL_SCENARIO')
            self.assertEqual(r['trace'][0]['resources'][0]['identity_provenance']['pair_id'],'valid')
            self.assertEqual(r['new_scope_complete_declared'],0)
            self.assertIn(b'\r\n\r\n[RMS ',data)
            self.assertNotIn(b'KATSRC_KATAL',data)
            spec['rms_ref']='6';p.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'absolute RMS'):apply(*args)
            spec['rms_ref']='5';spec['evidence']='';p.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'decision text'):apply(*args)

    def test_individual_resource_only_packet_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target,sha,p,decisions,root=fixture(Path(tmp))
            target.write_bytes(target.read_bytes().replace(b'1 0001-01\t1\t0001-01',b'2 0002-01\t2\t0002-01').replace(b'na=install\r\n',b'na=unrelated\r\n'))
            queries={'1':dict(resources=[dict(terms=['material'],type='M',reason='synthetic material lookup')])}
            saved=packet(db,target,sha,1,queries)
            self.assertEqual(saved['rows'][0]['candidates'],[])
            self.assertEqual(saved['rows'][0]['resource_candidates'][0]['matches'][0]['rms_ref'],'5')
            p.write_text(json.dumps(saved))
            spec=dict(pair_id='valid',donor_position='10',rms_ref='5',unit_norm='0.75',
                calculation='1.5 units / 2 work units',evidence='synthetic source quantity')
            choice=dict(mode='INDIVIDUAL_SCENARIO',scope_complete=False,variant_reviewed=True,
                reason='individual operation',scope_evidence='synthetic BOQ',review_note='scenario',individual_resources=[spec])
            d=dict(packet_sha256=digest(p.read_bytes()),target_sha256=digest(target.read_bytes()),choices={'1':choice})
            decisions.write_text(json.dumps(d))
            data,r=apply(db,target,sha,p,decisions,root)
            _,positions,_=inspect(data)
            self.assertEqual(positions['1']['links'][0][1]['il'],'1,50')
            self.assertEqual(r['modes'],{'INDIVIDUAL_SCENARIO':1})
            spec['rms_ref']='6';decisions.write_text(json.dumps(d))
            with self.assertRaisesRegex(ValueError,'Unknown resource candidate'):
                apply(db,target,sha,p,decisions,root)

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
