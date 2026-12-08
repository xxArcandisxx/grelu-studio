"""Private streaming reference ingestion and persistent, owner-scoped metadata."""
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3

ID = re.compile(r'^custom-[0-9a-f]{32}$')
CONTIG = re.compile(r'^[A-Za-z0-9_.-]{1,200}$')
DEFAULTS = {'MAX_UPLOAD_BYTES':64*1024*1024, 'MAX_BASES':60_000_000,
            'OWNER_QUOTA_BYTES':256*1024*1024, 'MAX_GENOMES':5,
            'GLOBAL_QUOTA_BYTES':1024*1024*1024, 'GLOBAL_MAX_GENOMES':100, 'MAX_CONTIGS':1000,
            'MAX_LINE_BYTES':1024*1024}
_verified = {}


def settings():
    from flask import current_app
    try:
        values={key:int(current_app.config.get('GENOME_'+key) if current_app.config.get('GENOME_'+key) is not None else os.environ.get('GRELU_GENOME_'+key,value)) for key,value in DEFAULTS.items()}
    except (TypeError,ValueError):
        raise ValueError('Genome limits must be positive integers; check GENOME_* configuration.') from None
    if any(value<=0 for value in values.values()):raise ValueError('Genome limits must be positive integers.')
    return values


def root():
    from flask import current_app
    path = Path(current_app.config.get('GENOME_STORAGE_ROOT') or os.environ.get('GRELU_GENOME_STORAGE_ROOT') or Path(current_app.instance_path)/'genomes').resolve()
    static = Path(current_app.static_folder).resolve() if current_app.static_folder else None
    if static and (path == static or static in path.parents):
        raise ValueError('Genome storage must be outside the public static directory.')
    return path


def _db():
    folder=root(); folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    db=sqlite3.connect(folder/'genomes.sqlite3',timeout=20); db.row_factory=sqlite3.Row
    db.execute('''CREATE TABLE IF NOT EXISTS genomes (
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL, created TEXT NOT NULL,
        status TEXT NOT NULL, reserved INTEGER NOT NULL, metadata TEXT NOT NULL DEFAULT '{}')''')
    db.commit(); return db


@contextlib.contextmanager
def _lock(exclusive=False):
    folder=root(); folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    with (folder/'.lock').open('a+b') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
        try: yield
        finally: fcntl.flock(handle,fcntl.LOCK_UN)


def list_genomes(owner):
    if not (root()/'genomes.sqlite3').exists(): return []
    with contextlib.closing(_db()) as db:
        rows=db.execute('SELECT * FROM genomes WHERE owner=? ORDER BY created DESC',(owner,)).fetchall()
    return [_public(row) for row in rows]


def _public(row):
    return {**json.loads(row['metadata']), **{key:row[key] for key in ('id','name','created','status')}}


def get_genome(identifier,owner):
    if not ID.fullmatch(identifier or '') or not (root()/'genomes.sqlite3').exists(): return None
    with contextlib.closing(_db()) as db:
        row=db.execute('SELECT * FROM genomes WHERE id=? AND owner=?',(identifier,owner)).fetchone()
    return _public(row) if row else None


def _hash(path):
    with path.open('rb') as stream: return hashlib.file_digest(stream,'sha256').hexdigest()


@contextlib.contextmanager
def lease(identifier,owner):
    """Deletion cannot race extraction. Verify content once per file stat signature."""
    with _lock():
        item=get_genome(identifier,owner)
        if not item or item['status']!='ready':
            raise ValueError('Uploaded genome is unavailable, deleted, or not owned by this session/account.')
        folder=root()/identifier
        try:
            for filename,checksum in [('reference.fa',item['sha256']),('reference.fa.fai',item['index_sha256'])]:
                path=folder/filename; stat=path.stat()
                key=(str(path),stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns,checksum)
                if key not in _verified:
                    if _hash(path)!=checksum: raise ValueError('Uploaded genome integrity check failed; delete this genome and upload a new copy before analysis.')
                    if len(_verified)>256:_verified.clear()
                    _verified[key]=True
            yield folder/'reference.fa'
        except OSError:
            raise ValueError('Uploaded genome files are unavailable; historical snapshots remain readable.') from None


def upload_genome(owner,name,filename,stream):
    name=name.strip()
    if not name or len(name)>100 or any(ord(c)<32 for c in name):
        raise ValueError('Use a genome name of 1–100 characters without control characters.')
    if Path(filename or '').suffix.lower() not in ('.fa','.fasta','.fna'):
        raise ValueError('Upload an uncompressed .fa, .fasta or .fna reference genome.')
    limits=settings(); identifier='custom-'+secrets.token_hex(16)
    # Reserve enough space for original + canonical + bounded index overhead.
    reservation=2*limits['MAX_UPLOAD_BYTES']+limits['MAX_UPLOAD_BYTES']//60+limits['MAX_CONTIGS']*500+4096
    with contextlib.closing(_db()) as db:
        db.execute('BEGIN IMMEDIATE')
        used,count=db.execute('SELECT COALESCE(SUM(reserved),0),COUNT(*) FROM genomes WHERE owner=?',(owner,)).fetchone()
        global_used,global_count=db.execute('SELECT COALESCE(SUM(reserved),0),COUNT(*) FROM genomes').fetchone()
        if global_count>=limits['GLOBAL_MAX_GENOMES'] or global_used+reservation>limits['GLOBAL_QUOTA_BYTES']:
            raise ValueError('Global genome storage limit reached. Remove unused genomes or increase the configured global limits.')
        if count>=limits['MAX_GENOMES'] or used+reservation>limits['OWNER_QUOTA_BYTES']:
            raise ValueError('Genome storage quota reached. Delete an unused genome or increase the configured limits.')
        db.execute('INSERT INTO genomes(id,owner,name,created,status,reserved) VALUES (?,?,?,?,?,?)',
            (identifier,owner,name,datetime.now(timezone.utc).isoformat(),'uploading',reservation));db.commit()
    stage=root()/('.upload-'+identifier); final=root()/identifier
    try:
        stage.mkdir(mode=0o700)
        metadata=_ingest(stream,stage,limits)
        with _lock(exclusive=True), contextlib.closing(_db()) as db:
            db.execute('BEGIN IMMEDIATE')
            for row in db.execute("SELECT metadata FROM genomes WHERE owner=? AND status='ready'",(owner,)):
                if json.loads(row['metadata']).get('sha256')==metadata['sha256']:
                    raise ValueError('This genome sequence and contig structure are already uploaded in your library.')
            if not db.execute("SELECT 1 FROM genomes WHERE id=? AND owner=? AND status='uploading'",(identifier,owner)).fetchone():
                raise ValueError('Upload was removed before completion.')
            os.replace(stage,final)
            db.execute("UPDATE genomes SET status='ready',reserved=?,metadata=? WHERE id=? AND owner=?",
                (metadata['storage_bytes'],json.dumps(metadata),identifier,owner)); db.commit()
        return get_genome(identifier,owner)
    except BaseException:
        shutil.rmtree(stage,ignore_errors=True);shutil.rmtree(final,ignore_errors=True)
        with contextlib.closing(_db()) as db:
            db.execute('DELETE FROM genomes WHERE id=? AND owner=?',(identifier,owner));db.commit()
        raise


def _ingest(stream,folder,limits):
    """Validate strict FASTA while streaming to 60-column DNA + standard FAI.

    Lowercase DNA is accepted case-insensitively. Sequence positions are never
    removed: internal whitespace, blank sequence lines and other alphabets reject.
    """
    contigs=[]; seen=set(); total=0; input_size=0; digest=hashlib.sha256()
    identifier=None; count=0; offset=0; pending=b''
    with (folder/'original.fa').open('wb') as original, (folder/'reference.fa').open('wb') as fasta, (folder/'reference.fa.fai').open('w',encoding='ascii') as index:
        def finish():
            nonlocal pending
            if identifier is None: return
            if not count: raise ValueError(f'Contig {identifier!r} has no sequence.')
            if pending: fasta.write(pending+b'\n');pending=b''
            width=min(60,count)
            index.write(f'{identifier}\t{count}\t{offset}\t{width}\t{width+1}\n')
            contigs.append({'name':identifier,'length':count})
        line_number=0
        while True:
            raw=stream.readline(limits['MAX_LINE_BYTES']+1)
            if not raw: break
            line_number+=1; input_size+=len(raw)
            if len(raw)>limits['MAX_LINE_BYTES']: raise ValueError('FASTA line is too long; wrap sequence lines within the configured line limit.')
            if input_size>limits['MAX_UPLOAD_BYTES']: raise ValueError('Genome upload exceeds the configured byte limit.')
            digest.update(raw);original.write(raw)
            line=raw[:-2] if raw.endswith(b'\r\n') else raw[:-1] if raw.endswith(b'\n') else raw
            if line.startswith(b'>'):
                finish()
                try: header=line[1:].decode('ascii')
                except UnicodeDecodeError: raise ValueError('FASTA headers must use ASCII text.') from None
                if not header or header[0].isspace() or any(ord(c)<32 and c!='\t' for c in header):
                    raise ValueError('FASTA headers need a nonempty contig identifier immediately after >.')
                identifier=header.split()[0]
                if not CONTIG.fullmatch(identifier): raise ValueError('Contig IDs must use 1–200 letters, numbers, underscores, dots or hyphens.')
                if identifier in seen: raise ValueError(f'Duplicate contig identifier: {identifier}.')
                seen.add(identifier)
                if len(seen)>limits['MAX_CONTIGS']:raise ValueError('Genome exceeds the configured contig limit.')
                fasta.write(b'>'+identifier.encode('ascii')+b'\n');offset=fasta.tell();count=0
            else:
                if identifier is None: raise ValueError('Reference FASTA must start with a >contig header; empty files are invalid.')
                upper=line.upper()
                if not upper or any(base not in b'ACGTN' for base in upper):
                    raise ValueError(f'FASTA line {line_number}: use only A/C/G/T/N bases; blank lines, whitespace and invalid encodings are not accepted.')
                total+=len(upper);count+=len(upper)
                if total>limits['MAX_BASES']:raise ValueError('Genome exceeds the configured total-base limit.')
                block=pending+upper; full=len(block)//60*60
                for at in range(0,full,60):fasta.write(block[at:at+60]+b'\n')
                pending=block[full:]
        if identifier is None: raise ValueError('Upload a nonempty FASTA with at least one contig.')
        finish()
        for handle in (original,fasta,index):handle.flush();os.fsync(handle.fileno())
    from core.genomic_inputs import IndexedFasta
    IndexedFasta(folder/'reference.fa')
    return {'contigs':contigs,'total_bases':total,'upload_bytes':input_size,
            'storage_bytes':sum(p.stat().st_size for p in folder.iterdir()),
            'upload_sha256':digest.hexdigest(),'sha256':_hash(folder/'reference.fa'),
            'index_sha256':_hash(folder/'reference.fa.fai'),
            'normalization':'Uppercase A/C/G/T/N, 60-column wrapping and LF newlines; base positions unchanged',
            'assembly':'custom (user supplied; assembly unverified)'}


def delete_genome(identifier,owner):
    with _lock(exclusive=True):
        item=get_genome(identifier,owner)
        if not item:return False
        with contextlib.closing(_db()) as db:
            db.execute('BEGIN IMMEDIATE')
            # Both names are generated from a validated server ID, never an uploaded filename.
            for folder in (root()/identifier,root()/('.upload-'+identifier)):
                if folder.exists():shutil.rmtree(folder)
            db.execute('DELETE FROM genomes WHERE id=? AND owner=?',(identifier,owner));db.commit()
    return True


def claim_genomes(guest,account):
    if not (root()/'genomes.sqlite3').exists():return
    with contextlib.closing(_db()) as db:
        db.execute('UPDATE genomes SET owner=? WHERE owner=?',(account,guest));db.commit()
