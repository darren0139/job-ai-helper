"""B2.30a.2: workspace-local exact PDF reuse; never score or approve."""
from __future__ import annotations

import functools
import hashlib
import json
import locale
import os
import platform
import shutil
import sqlite3
import sys
import tempfile
import time
import zipfile
from contextvars import ContextVar
from pathlib import Path
from xml.etree import ElementTree as ET

# Preserve v1 environment and key namespace so existing rows remain usable.
VERSION = 'b230a-native-pdf-cache-v1'
LOOKUP_VERSION = 'b230a2-cross-application-v1'
CROSS_ENV = 'JOB_AI_HELPER_NATIVE_RENDER_CACHE_CROSS_APPLICATION'
CACHE_PATH = Path('outputs/native_render_cache_b230.sqlite3')
MAX_BYTES = 512 * 1024 * 1024
MAX_ROWS = 2000
MAX_ITEM_BYTES = 16 * 1024 * 1024
MAX_AGE = 14 * 86400
_ACTIVE = ContextVar('b230_native_render_cache', default=None)


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _json_hash(data):
    return _hash(json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode())


def package_identity(path):
    """Hash every uncompressed OPC member; ignore only ZIP packaging metadata.

    Dynamic fields, external resources, and embedded/active content bypass cache.
    Ordinary hyperlink relationships are safe; external images/templates are not.
    """
    try:
        with zipfile.ZipFile(path) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            names = [i.filename for i in infos]
            if len(names) != len(set(names)) or 'word/document.xml' not in names:
                return None
            if sum(i.file_size for i in infos) > 64 * 1024 * 1024:
                return None
            parts = []
            for name in sorted(names):
                low = name.lower()
                if any(x in low for x in ('vbaproject', '/embeddings/', '/activex/', '/afchunk')):
                    return None
                data = z.read(name)
                if low.endswith(('.xml', '.rels')):
                    root = ET.fromstring(data)
                    for node in root.iter():
                        local = node.tag.rsplit('}', 1)[-1]
                        if local in {'instrText','fldSimple','altChunk','object','subDoc','mailMerge','fldChar'}:
                            return None
                        if (local == 'Relationship' and node.attrib.get('TargetMode','').lower() == 'external'
                                and not node.attrib.get('Type','').endswith('/hyperlink')):
                            return None
                parts.append((name, _hash(data)))
            return _json_hash(parts)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError, RuntimeError):
        return None


def environment_identity(soffice):
    """Local rendering identity. Font/config metadata changes invalidate entries."""
    executable = Path(shutil.which(str(soffice)) or str(soffice)).resolve(strict=True)
    info = []
    # LibreOffice executable and companion binaries/config: changes invalidate.
    for p in sorted(executable.parent.iterdir(), key=lambda p: str(p).casefold()):
        if p.is_file():
            st = p.stat()
            info.append((str(p), st.st_size, st.st_mtime_ns, st.st_ctime_ns))
    roots = [executable.parent.parent / "share" / "registry",
             executable.parent.parent / "share" / "fonts",
             executable.parent.parent / "share" / "config"]
    if sys.platform == 'win32':
        roots += [Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts']
        local = os.environ.get('LOCALAPPDATA')
        if local:
            roots.append(Path(local) / 'Microsoft/Windows/Fonts')
    elif sys.platform == 'darwin':
        roots += [Path('/System/Library/Fonts'), Path('/Library/Fonts'), Path.home()/'Library/Fonts']
    else:
        roots += [Path('/usr/share/fonts'), Path('/usr/local/share/fonts'), Path.home()/'.fonts',
                  Path.home()/'.local/share/fonts', Path('/etc/fonts'), Path.home()/'.config/fontconfig']
    for root in roots:
        if root.exists():
            for p in sorted(root.rglob('*'), key=lambda p: str(p).casefold()):
                if p.is_file():
                    st = p.stat()
                    info.append((str(p), st.st_size, st.st_mtime_ns, st.st_ctime_ns))
    registry = []
    if sys.platform == 'win32':
        import winreg
        for hive_name, hive in [('HKLM',winreg.HKEY_LOCAL_MACHINE),('HKCU',winreg.HKEY_CURRENT_USER)]:
            for sub in ('Fonts','FontSubstitutes','FontLink\\SystemLink'):
                try:
                    with winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows NT\CurrentVersion'+'\\'+sub) as k:
                        for i in range(winreg.QueryInfoKey(k)[1]):
                            registry.append((hive_name,sub,winreg.EnumValue(k,i)))
                except FileNotFoundError:
                    pass
    return _json_hash({'version': VERSION, 'exe': str(executable), 'platform': platform.platform(),
                       'files': info, 'registry': registry, 'system_locale': locale.getlocale(),
                       'locale': [os.environ.get(k,'') for k in
                       ('LANG','LC_ALL','LC_CTYPE','TZ','FONTCONFIG_FILE','FONTCONFIG_PATH','SAL_USE_VCLPLUGIN')],
                       'epoch': os.environ.get('JOB_AI_HELPER_NATIVE_RENDER_CACHE_EPOCH','')})


def _pdf_valid(data):
    if not data.startswith(b'%PDF-') or len(data) > MAX_ITEM_BYTES:
        return False
    try:
        import fitz
        with fitz.open(stream=data, filetype='pdf') as doc:
            return not doc.is_encrypted and not doc.is_repaired and doc.page_count > 0
    except Exception:
        return False


def _atomic_pdf(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.b230-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data)
        os.replace(name, path)
    finally:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
    return path


class RenderCache:
    def __init__(self, application_id, path=None, env_factory=None, *, cross_application=True):
        self.application_id = int(application_id)
        self.path = Path(path if path is not None else CACHE_PATH).resolve()
        self.pdf_enabled = self.layout_enabled = True
        self.env_factory = env_factory or environment_identity
        self.env = {}
        self.cross_application = bool(cross_application) and os.environ.get(
            CROSS_ENV, 'on').strip().lower() not in {'off','0','false','no'}
        # Map the old per-application key to the two identities needed for exact lookup.
        self._identities = {}
        self.stats = {'hits':0,'misses':0,'stores':0,'bypassed':0,'errors':0,
                      'avoided_pdf_conversions':0,'cache_version':VERSION,
                      'lookup_version':LOOKUP_VERSION,
                      'cross_application_enabled':self.cross_application,
                      'same_application_hits':0,'cross_application_hits':0,
                      'layout_hits':0,'layout_misses':0,'layout_stores':0,
                      'cross_application_source_ids':{},'miss_reasons':{},
                      'bypass_reasons':{},'invalid_entries':{}}

    def _count(self, name, reason):
        counts = self.stats[name]
        counts[reason] = counts.get(reason,0) + 1

    def key(self, path, soffice):
        try:
            content = package_identity(path)
            if not content or not soffice:
                self.stats['bypassed'] += 1
                self._count('bypass_reasons','unsupported_or_unreadable_docx' if not content else 'renderer_unavailable')
                return None
            exe = str(soffice)
            if exe not in self.env:
                self.env[exe] = self.env_factory(soffice)
            env = self.env[exe]
            key = _json_hash([VERSION, self.application_id, env, content])
            self._identities[key] = (env,content)
            return key
        except Exception:
            self.stats['errors'] += 1
            self._count('bypass_reasons','identity_error')
            return None

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=0.25)
        try:
            con.execute('CREATE TABLE IF NOT EXISTS pdf_cache (key TEXT PRIMARY KEY, application_id INTEGER NOT NULL, pdf BLOB NOT NULL, digest TEXT NOT NULL, size INTEGER NOT NULL, touched REAL NOT NULL)')
            con.commit()
            return con
        except Exception:
            con.close()
            raise

    def _compatible_rows(self, con, key):
        # Prefer the original application's entry. Cross lookup derives the exact
        # legacy hash for every other owner in this *same local cache database*.
        # No fuzzy matching, no schema migration, no copied rows or PDF duplication.
        yield key, self.application_id
        if not self.cross_application or key not in self._identities:
            return
        env, content = self._identities[key]
        owners = con.execute('SELECT DISTINCT application_id FROM pdf_cache WHERE application_id<>? ORDER BY application_id',
                             (self.application_id,)).fetchall()
        possible = {_json_hash([VERSION, owner, env, content]):owner for (owner,) in owners if isinstance(owner,int)}
        keys = list(possible)
        # Stay below SQLite's conservative parameter limit. Query only matching metadata;
        # PDF blobs are read one at a time after the owner/key relationship is checked.
        matches = []
        for start in range(0,len(keys),200):
            chunk = keys[start:start+200]
            sql = 'SELECT key,application_id,touched FROM pdf_cache WHERE key IN (' + ','.join('?' for _ in chunk) + ')'
            for found,owner,touched in con.execute(sql,chunk):
                if possible.get(found)==owner:
                    matches.append((found,owner,touched))
        for found,owner,_ in sorted(matches,key=lambda r:(-r[2],r[0])):
            yield found,owner

    def get(self, key, destination):
        if key is None:
            return None
        invalid = set()
        try:
            from contextlib import closing
            with closing(self._connect()) as con:
                for candidate,owner in self._compatible_rows(con,key):
                    row = con.execute('SELECT pdf,digest,touched FROM pdf_cache WHERE key=? AND application_id=?',
                                      (candidate,owner)).fetchone()
                    if row is None:
                        continue
                    data,digest,touched = row
                    if time.time()-touched > MAX_AGE:
                        reason = 'expired'
                    elif _hash(data)!=digest or not _pdf_valid(data):
                        reason = 'invalid_pdf_or_digest'
                    else:
                        result = _atomic_pdf(destination, data)
                        self.stats['hits'] += 1
                        self.stats['avoided_pdf_conversions'] += 1
                        if owner==self.application_id:
                            self.stats['same_application_hits'] += 1
                        else:
                            self.stats['cross_application_hits'] += 1
                            self._count('cross_application_source_ids',str(owner))
                        try:
                            con.execute('UPDATE pdf_cache SET touched=? WHERE key=? AND application_id=? AND digest=?',
                                        (time.time(),candidate,owner,digest))
                            con.commit()
                        except sqlite3.Error:
                            self.stats['errors'] += 1
                        return result
                    invalid.add(reason)
                    self._count('invalid_entries',reason)
                    # Do not delete a replacement written by another process meanwhile.
                    con.execute('DELETE FROM pdf_cache WHERE key=? AND application_id=? AND digest=? AND touched=?',
                                (candidate,owner,digest,touched))
                    con.commit()
            self.stats['misses'] += 1
            self._count('miss_reasons','invalid_pdf_or_digest' if 'invalid_pdf_or_digest' in invalid else
                        'expired' if 'expired' in invalid else 'no_exact_document_environment_match')
        except Exception:
            self.stats['errors'] += 1
            self._count('miss_reasons','cache_lookup_error')
        return None

    def put(self, key, source, soffice, pdf):
        if key is None or pdf is None:
            return
        try:
            # Re-read DOCX after rendering. Never store if the input changed.
            if self.key(source,soffice)!=key:
                return
            p = Path(pdf)
            if p.stat().st_size > MAX_ITEM_BYTES:
                return
            data = p.read_bytes()
            if not _pdf_valid(data):
                return
            from contextlib import closing
            with closing(self._connect()) as con:
                with con:
                    now=time.time()
                    con.execute('INSERT OR REPLACE INTO pdf_cache VALUES (?,?,?,?,?,?)',
                                (key,self.application_id,data,_hash(data),len(data),now))
                    con.execute('DELETE FROM pdf_cache WHERE touched < ?', (now-MAX_AGE,))
                    # Bound logical payload and row count. Deleted pages are reused by SQLite.
                    rows=con.execute('SELECT key,size FROM pdf_cache ORDER BY touched DESC,key').fetchall()
                    used=0; drop=[]
                    for i,(old,size) in enumerate(rows):
                        used += size
                        if i>=MAX_ROWS or used>MAX_BYTES:
                            drop.append((old,))
                    con.executemany('DELETE FROM pdf_cache WHERE key=?',drop)
                self.stats['stores']+=1
        except Exception:
            self.stats['errors']+=1

    def _layout_connection(self):
        con = self._connect()
        try:
            con.execute("""CREATE TABLE IF NOT EXISTS layout_cache (
                key TEXT PRIMARY KEY, application_id INTEGER NOT NULL, geometry TEXT NOT NULL,
                digest TEXT NOT NULL, touched REAL NOT NULL
            )""")
            return con
        except sqlite3.Error:
            con.close()
            raise

    def get_layout(self, key):
        if not self.layout_enabled:
            return None
        from contextlib import closing

        try:
            with closing(self._layout_connection()) as con:
                row = con.execute("SELECT application_id, geometry, digest FROM layout_cache "
                                  "WHERE key=? AND touched>?", (key, time.time() - MAX_AGE)).fetchone()
            if row and (self.cross_application or row[0] == self.application_id):
                geometry = json.loads(row[1])
                if _json_hash(geometry) == row[2] and geometry.get("status") == "measured":
                    self.stats["layout_hits"] += 1
                    return geometry
        except (OSError, sqlite3.Error, ValueError, TypeError):
            self.stats["errors"] += 1
        self.stats["layout_misses"] += 1
        return None

    def put_layout(self, key, geometry):
        if not self.layout_enabled:
            return
        from contextlib import closing

        try:
            payload = json.dumps(geometry, allow_nan=False)
            if len(payload) > 256 * 1024 or geometry.get("status") != "measured":
                return
            with closing(self._layout_connection()) as con, con:
                con.execute("INSERT OR REPLACE INTO layout_cache VALUES (?, ?, ?, ?, ?)",
                            (key, self.application_id, payload, _json_hash(geometry), time.time()))
                con.execute("DELETE FROM layout_cache WHERE touched<?", (time.time() - MAX_AGE,))
                con.execute("DELETE FROM layout_cache WHERE key IN "
                            "(SELECT key FROM layout_cache ORDER BY touched DESC LIMIT -1 OFFSET ?)",
                            (MAX_ROWS,))
            self.stats["layout_stores"] += 1
        except (OSError, sqlite3.Error, ValueError, TypeError):
            self.stats["errors"] += 1

    def receipt(self):
        return json.loads(json.dumps(self.stats))


def active_render_cache():
    return _ACTIVE.get()


def begin_render_cache(application_id, *, enabled=True, path=None, env_factory=None, cross_application=True):
    from tailoring import evidence_cache_lifecycle as lifecycle

    scope = None
    if enabled:
        try:
            settings = lifecycle.load_settings(Path(path) if path is not None else CACHE_PATH)
            if lifecycle.native_workspace_enabled(settings):
                scope = RenderCache(application_id, path, env_factory, cross_application=cross_application)
                scope.pdf_enabled = lifecycle.native_enabled(settings, "pdf_cache")
                scope.layout_enabled = lifecycle.native_enabled(settings, "layout_cache")
        except (OSError, ValueError):
            pass
    return scope, _ACTIVE.set(scope)


def end_render_cache(token):
    _ACTIVE.reset(token)


def _dependencies(fn):
    return fn.__globals__['_find_libreoffice_executable'](), Path(fn.__globals__['PREVIEW_DIR']).resolve()


def cached_single_conversion(fn):
    @functools.wraps(fn)
    def wrapped(docx_path):
        cache=_ACTIVE.get()
        if cache is None or not cache.pdf_enabled:
            return fn(docx_path)
        source=Path(docx_path).resolve()
        try:
            soffice,preview=_dependencies(fn)
            key=cache.key(source,soffice)
            if key:
                hit=cache.get(key,preview/f'{source.stem}.pdf')
                if hit is not None:
                    return hit
        except Exception:
            cache.stats['errors']+=1
            key=None; soffice=None
        result=fn(docx_path)
        cache.put(key,source,soffice,result)
        return result
    return wrapped


def cached_batch_conversion(fn):
    @functools.wraps(fn)
    def wrapped(docx_paths, *, deadline=None):
        cache=_ACTIVE.get()
        if cache is None or not cache.pdf_enabled:
            return fn(docx_paths, **({'deadline':deadline} if deadline is not None else {}))
        paths=list(dict.fromkeys(Path(p).resolve() for p in docx_paths))
        # Existing converter uses stem-based filenames. Never split colliding outputs.
        if len({p.stem.casefold() for p in paths})!=len(paths) or (deadline is not None and time.perf_counter()>=deadline):
            return fn(docx_paths, **({'deadline':deadline} if deadline is not None else {}))
        hits={}; keys={}; misses=[]
        try:
            soffice,preview=_dependencies(fn)
        except Exception:
            cache.stats['errors']+=1
            return fn(docx_paths, **({'deadline':deadline} if deadline is not None else {}))
        for source in paths:
            key=cache.key(source,soffice)
            keys[str(source)]=key
            hit=None
            if key and (deadline is None or time.perf_counter()<deadline):
                hit=cache.get(key,preview/f'{source.stem}.pdf')
            if hit is None:
                misses.append(source)
            else:
                hits[str(source)]=hit
        if misses:
            # Native batch fallback may call the single converter. Count/store only once.
            token=_ACTIVE.set(None)
            try:
                results,diag=fn(misses, **({'deadline':deadline} if deadline is not None else {}))
            finally:
                _ACTIVE.reset(token)
            if not diag.get('timed_out') and diag.get('batch_return_code')==0:
                for source in misses:
                    cache.put(keys[str(source)],source,soffice,results.get(str(source)))
        else:
            results={}
            diag={'batch_process_count':0,'fallback_process_count':0,'missing_source_count':0,
                  'batch_return_code':None,'timed_out':False,'timeout_seconds':None}
        diag=dict(diag,requested_count=len(paths),persistent_pdf_cache_hits=len(hits),
                  persistent_pdf_cache_misses=len(misses))
        return {str(p):hits.get(str(p),results.get(str(p))) for p in paths},diag
    return wrapped
