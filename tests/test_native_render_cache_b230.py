from __future__ import annotations

import os
import sqlite3
import tempfile
import time
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import fitz
from resume_builder import native_render_cache_b230 as cache

PREVIEW_DIR = Path('.')


def _find_libreoffice_executable():
    return 'fixture-soffice'


def make_doc(path, text='same', *, field=False, stamp=(2024,1,1,0,0,0), external=False):
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'
           + text + '</w:t></w:r>' + ('<w:fldSimple w:instr="DATE"/>' if field else '') + '</w:p></w:body></w:document>')
    with zipfile.ZipFile(path,'w') as z:
        z.writestr(zipfile.ZipInfo('word/document.xml',stamp),xml)
        z.writestr('[Content_Types].xml','<Types/>')
        if external:
            z.writestr('word/_rels/document.xml.rels','<Relationships><Relationship Type="image" TargetMode="External" Target="https://example.invalid/x"/></Relationships>')
    return path


def make_pdf(path):
    with fitz.open() as doc:
        page=doc.new_page()
        page.insert_text((70,70),'Local fixture')
        doc.save(str(path))
    return path


class NativeRenderCacheTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        global PREVIEW_DIR
        old=PREVIEW_DIR
        PREVIEW_DIR=self.root/'previews'; PREVIEW_DIR.mkdir()
        self.addCleanup(lambda:globals().__setitem__('PREVIEW_DIR',old))
        self.db=self.root/'cache.sqlite3'; self.calls=[]
        self.a=make_doc(self.root/'a.docx')
        self.b=make_doc(self.root/'b.docx',stamp=(2025,2,1,0,0,0))
        self.c=make_doc(self.root/'c.docx','different')
        self.open_scope()

    def open_scope(self, application_id=42, environment='env-A'):
        self.scope,token=cache.begin_render_cache(application_id,path=self.db,env_factory=lambda _:environment)
        self.addCleanup(cache.end_render_cache,token)

    def single(self, path):
        self.calls.append(str(path))
        return make_pdf(PREVIEW_DIR/(Path(path).stem+'.pdf'))

    def batch(self, paths, *, deadline=None):
        self.calls.append(('batch',len(paths),deadline))
        return {str(p):make_pdf(PREVIEW_DIR/(Path(p).stem+'.pdf')) for p in paths}, {
            'batch_return_code':0,'timed_out':False,'batch_process_count':1,'fallback_process_count':0,'missing_source_count':0}

    def single_wrapper(self):
        return cache.cached_single_conversion(lambda path:self.single(path))

    def batch_wrapper(self):
        return cache.cached_batch_conversion(lambda paths,**kw:self.batch(paths,**kw))

    def test_same_opc_contents_ignore_zip_timestamps(self):
        self.assertEqual(cache.package_identity(self.a),cache.package_identity(self.b))
        self.assertNotEqual(cache.package_identity(self.a),cache.package_identity(self.c))

    def test_persistent_hit_across_scopes_fresh_output_path(self):
        first=self.single_wrapper()(self.a); expected=first.read_bytes(); first.unlink()
        self.open_scope(); second=self.single_wrapper()(self.b)
        self.assertEqual(second.resolve(strict=True),(PREVIEW_DIR/'b.pdf').resolve(strict=True)); self.assertEqual(second.read_bytes(),expected)
        self.assertEqual(len(self.calls),1); self.assertEqual(self.scope.stats['hits'],1)

    def test_changed_content_and_environment_miss(self):
        self.single_wrapper()(self.a); self.single_wrapper()(self.c)
        self.open_scope(environment='env-B'); self.single_wrapper()(self.b)
        self.assertEqual(len(self.calls),3)

    def test_application_isolation(self):
        self.single_wrapper()(self.a)
        with patch.dict(os.environ,{cache.CROSS_ENV:'off'}):
            self.open_scope(application_id=43)
        self.single_wrapper()(self.b)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.scope.stats['cross_application_hits'],0)
        self.assertFalse(self.scope.stats['cross_application_enabled'])

    def test_cross_application_reuse_without_duplicate_row(self):
        expected=self.single_wrapper()(self.a).read_bytes()
        self.open_scope(application_id=43)
        out=self.single_wrapper()(self.b)
        self.assertEqual(out.resolve(strict=True),(PREVIEW_DIR/'b.pdf').resolve(strict=True))
        self.assertEqual(out.read_bytes(),expected)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.scope.stats['cross_application_hits'],1)
        self.assertEqual(self.scope.stats['same_application_hits'],0)
        self.assertEqual(self.scope.stats['cross_application_source_ids'],{'42':1})
        with closing(sqlite3.connect(self.db)) as con:
            self.assertEqual(con.execute('SELECT application_id FROM pdf_cache').fetchall(),[(42,)])

    def test_legacy_v1_row_reuse_without_migration(self):
        data=make_pdf(PREVIEW_DIR/'old.pdf').read_bytes()
        key=cache._json_hash(['b230a-native-pdf-cache-v1',99,'env-A',cache.package_identity(self.a)])
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('CREATE TABLE pdf_cache (key TEXT PRIMARY KEY, application_id INTEGER NOT NULL, pdf BLOB NOT NULL, digest TEXT NOT NULL, size INTEGER NOT NULL, touched REAL NOT NULL)')
            con.execute('INSERT INTO pdf_cache VALUES (?,?,?,?,?,?)',(key,99,data,cache._hash(data),len(data),time.time()))
        self.assertEqual(self.single_wrapper()(self.b).read_bytes(),data)
        self.assertEqual(self.calls,[])
        self.assertEqual(self.scope.stats['cross_application_source_ids'],{'99':1})

    def test_prefer_same_application(self):
        self.single_wrapper()(self.a)
        with patch.dict(os.environ,{cache.CROSS_ENV:'off'}):
            self.open_scope(application_id=43); self.single_wrapper()(self.b)
        self.open_scope(application_id=43); self.single_wrapper()(self.a)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.scope.stats['same_application_hits'],1)
        self.assertEqual(self.scope.stats['cross_application_hits'],0)

    def test_cross_application_changed_content_and_environment(self):
        self.single_wrapper()(self.a)
        self.open_scope(application_id=43,environment='env-B'); self.single_wrapper()(self.b)
        self.open_scope(application_id=44); self.single_wrapper()(self.c)
        self.assertEqual(len(self.calls),3)
        self.assertEqual(self.scope.stats['miss_reasons'],{'no_exact_document_environment_match':1})

    def test_cross_application_corrupt_and_expired(self):
        self.single_wrapper()(self.a)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('UPDATE pdf_cache SET pdf=?',(b'broken',))
        self.open_scope(application_id=43); self.single_wrapper()(self.b)
        self.assertEqual(self.scope.stats['miss_reasons'],{'invalid_pdf_or_digest':1})
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('UPDATE pdf_cache SET touched=0')
        self.open_scope(application_id=44); self.single_wrapper()(self.a)
        self.assertEqual(self.scope.stats['miss_reasons'],{'expired':1})
        self.assertEqual(len(self.calls),3)

    def test_cross_application_invalid_own_falls_back_to_valid_other(self):
        self.single_wrapper()(self.a)
        with patch.dict(os.environ,{cache.CROSS_ENV:'off'}):
            self.open_scope(application_id=43); self.single_wrapper()(self.b)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('UPDATE pdf_cache SET pdf=? WHERE application_id=43',(b'broken',))
        self.open_scope(application_id=43); self.single_wrapper()(self.b)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.scope.stats['cross_application_hits'],1)
        self.assertEqual(self.scope.stats['invalid_entries'],{'invalid_pdf_or_digest':1})
        self.assertEqual(self.scope.stats['misses'],0)

    def test_cross_application_mixed_batch(self):
        self.single_wrapper()(self.a); self.open_scope(application_id=43)
        results,diag=self.batch_wrapper()([self.b,self.c])
        self.assertEqual(len(results),2)
        self.assertEqual(diag['persistent_pdf_cache_hits'],1)
        self.assertEqual(self.calls[-1],('batch',1,None))
        self.assertEqual(self.scope.stats['cross_application_hits'],1)
        self.assertEqual(self.scope.stats['stores'],1)

    def test_workspace_isolation(self):
        self.single_wrapper()(self.a)
        self.db=self.root/'other_workspace.sqlite3'; self.open_scope(application_id=43)
        self.single_wrapper()(self.b)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.scope.stats['cross_application_hits'],0)

    def test_receipt_is_independent_and_serializable(self):
        self.single_wrapper()(self.a); self.open_scope(application_id=43)
        self.single_wrapper()(self.b)
        receipt=self.scope.receipt(); receipt['cross_application_source_ids']['42']=99
        self.assertEqual(self.scope.stats['cross_application_source_ids'],{'42':1})
        self.assertEqual(receipt['hits'],receipt['same_application_hits']+receipt['cross_application_hits'])

    def test_cross_application_explicit_disable(self):
        self.single_wrapper()(self.a)
        scope,token=cache.begin_render_cache(43,path=self.db,env_factory=lambda _:'env-A',cross_application=False)
        try:
            self.single_wrapper()(self.b)
            self.assertEqual(scope.stats['hits'],0)
            self.assertEqual(len(self.calls),2)
        finally: cache.end_render_cache(token)

    def test_diagnostics_for_bypass_and_lookup_error(self):
        f=make_doc(self.root/'field.docx',field=True)
        self.single_wrapper()(f)
        self.assertEqual(self.scope.stats['bypass_reasons'],{'unsupported_or_unreadable_docx':1})
        self.scope.path=self.root
        self.single_wrapper()(self.a)
        self.assertEqual(self.scope.stats['miss_reasons'],{'cache_lookup_error':1})

    def test_many_legacy_owners_chunked_lookup(self):
        self.single_wrapper()(self.a)
        data=make_pdf(PREVIEW_DIR/'many.pdf').read_bytes()
        with closing(sqlite3.connect(self.db)) as con, con:
            for owner in range(100,551):
                identity=cache.package_identity(self.b if owner==550 else self.c)
                key=cache._json_hash([cache.VERSION,owner,'env-A',identity])
                con.execute('INSERT INTO pdf_cache VALUES (?,?,?,?,?,?)',(key,owner,data,cache._hash(data),len(data),time.time()))
            con.execute('DELETE FROM pdf_cache WHERE application_id=42')
        self.open_scope(application_id=43); self.single_wrapper()(self.b)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.scope.stats['cross_application_source_ids'],{'550':1})

    def test_dynamic_fields_and_external_resources_bypass(self):
        f=make_doc(self.root/'field.docx',field=True)
        e=make_doc(self.root/'external.docx',external=True)
        for p in [f,e]:
            self.assertIsNone(cache.package_identity(p)); self.single_wrapper()(p); self.single_wrapper()(p)
        self.assertEqual(len(self.calls),4); self.assertEqual(self.scope.stats['stores'],0)

    def test_corrupt_cache_reconverts(self):
        self.single_wrapper()(self.a)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("UPDATE pdf_cache SET pdf=?",(b'broken',))
        self.single_wrapper()(self.b)
        self.assertEqual(len(self.calls),2); self.assertEqual(self.scope.stats['hits'],0)

    def test_expired_entry_reconverts(self):
        self.single_wrapper()(self.a)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute('UPDATE pdf_cache SET touched=0')
        self.single_wrapper()(self.b); self.assertEqual(len(self.calls),2)

    def test_batch_only_converts_misses_and_reports_original_membership(self):
        self.single_wrapper()(self.a)
        results,diag=self.batch_wrapper()([self.b,self.c,self.b])
        self.assertEqual(len(results),2); self.assertEqual(diag['requested_count'],2)
        self.assertEqual(diag['persistent_pdf_cache_hits'],1); self.assertEqual(self.calls[-1],('batch',1,None))
        self.open_scope(); _,diag=self.batch_wrapper()([self.b,self.c])
        self.assertEqual(diag['batch_process_count'],0); self.assertEqual(diag['persistent_pdf_cache_hits'],2)
        self.assertEqual(len(self.calls),2)

    def test_batch_deadline_forwarded_and_timeout_not_saved(self):
        def fail(paths,*,deadline=None):
            self.calls.append(deadline)
            return {str(p):make_pdf(PREVIEW_DIR/(p.stem+'.pdf')) for p in paths},{'timed_out':True,'batch_return_code':None}
        deadline=time.perf_counter()+100
        cache.cached_batch_conversion(fail)([self.a],deadline=deadline)
        self.assertEqual(self.calls,[deadline]); self.assertEqual(self.scope.stats['stores'],0)

    def test_bad_pdf_not_cached(self):
        def bad(path):
            out=PREVIEW_DIR/(Path(path).stem+'.pdf'); out.write_bytes(b'%PDF-bad'); return out
        cache.cached_single_conversion(bad)(self.a); self.assertEqual(self.scope.stats['stores'],0)

    def test_input_changed_during_render_not_cached(self):
        def changed(path):
            make_doc(path,'changed while rendering'); return self.single(path)
        cache.cached_single_conversion(changed)(self.a); self.assertEqual(self.scope.stats['stores'],0)

    def test_cache_io_failure_falls_back(self):
        self.scope.path=self.root # directory not a database
        self.single_wrapper()(self.a); self.assertEqual(len(self.calls),1); self.assertGreater(self.scope.stats['errors'],0)

    def test_disable_and_restore_scope(self):
        with patch.dict(os.environ,{'JOB_AI_HELPER_NATIVE_RENDER_CACHE':'off'}):
            scope,t=cache.begin_render_cache(42,path=self.db)
            try:
                self.assertIsNone(scope); self.single_wrapper()(self.a)
            finally: cache.end_render_cache(t)
        self.assertFalse(self.db.exists()); self.assertIs(cache._ACTIVE.get(),self.scope)

    def test_bounded_cache_eviction(self):
        with patch.object(cache,'MAX_ROWS',1):
            self.single_wrapper()(self.a); self.single_wrapper()(self.c)
            with closing(sqlite3.connect(self.db)) as con:
                self.assertEqual(con.execute('SELECT count(*) FROM pdf_cache').fetchone()[0],1)
        self.single_wrapper()(self.b); self.assertEqual(len(self.calls),3)

    def test_batch_stem_collision_bypasses_cache(self):
        self.single_wrapper()(self.a)
        other=self.root/'other'; other.mkdir(); d=make_doc(other/'a.docx')
        self.batch_wrapper()([self.a,d]); self.assertEqual(self.calls[-1],('batch',2,None))
        self.assertEqual(self.scope.stats['hits'],0)

    def test_no_scope_no_cache(self):
        t=cache._ACTIVE.set(None)
        try: self.single_wrapper()(self.a)
        finally: cache._ACTIVE.reset(t)
        self.assertFalse(self.db.exists())


if __name__=='__main__': unittest.main()
