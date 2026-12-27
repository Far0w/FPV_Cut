"""Named project documents and non-destructive local exports."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

import identity
from framing import check_setting
from music import check_energy
from planner import PACES, STRUCTURES
from tags import clean_tags
from vertical import check_compositions, chosen_layouts, switching

FORMAT = 'fpv-cut/1'
LIMIT = 16_000_000
STATUSES = ('todo', 'review', 'done')


def project_name(value):
    name = value.strip() if isinstance(value, str) else ''
    if (not name or len(name) > 80 or name.endswith('.') or
            re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or
            re.match(r'^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]) *(?:\.|$)', name, re.I)):
        raise ValueError('Enter a valid project name (1–80 characters, no path or reserved characters).')
    return name


def project_media(root):
    # A user may put several work folders inside the footage tree. Do not
    # include their outputs in the catalogue or output-size reference.
    for folder, dirs, names in os.walk(root):
        path = Path(folder)
        if '.fpv-cut' in dirs:
            dirs[:] = [d for d in dirs if d not in ('.fpv-cut', 'Exports', 'Shorts')]
        for name in sorted(names):
            yield path/name


def validate(data, media):
    if not isinstance(data, dict) or not all(isinstance(data.get(k), list) for k in ('clips','beats')):
        raise ValueError('Choose an FPV Cut project or a legacy markers JSON file.')
    video = {m['name'] for m in media if m['kind']=='video'}
    audio = {m['name'] for m in media if m['kind']=='audio'}
    def number(x):
        return type(x) in (float,int) and 0 <= x < 1e12 and math.isfinite(x)
    def marker(c):
        return (isinstance(c,dict) and number(c.get('t')) and
                type(c.get('rating',3)) is int and 1 <= c.get('rating',3) <= 5)
    for c in data['clips']:
        if not marker(c) or not isinstance(c.get('label',''),str) or not isinstance(c.get('sync',True),bool):
            raise ValueError('Invalid flight moment.')
        if 'tags' in c:
            c['tags'] = clean_tags(c['tags'])
        if c.get('name') not in video:
            raise ValueError(f"Missing footage: {c.get('name')}. Check your source folder.")
        if 'before' in c or 'after' in c:
            a,b = c.get('before'),c.get('after')
            if not (number(a) and number(b) and max(a,b)<=86400 and a+b>0):
                raise ValueError('Invalid In / Out limits.')
        elif not number(c.get('duration',4)) or not 0<c.get('duration',4)<=86400:
            raise ValueError('Invalid duration.')
    if data['beats'] and data.get('music') not in audio:
        raise ValueError('Missing music. Check your source folder.')
    if not all(number(b) or marker(b) for b in data['beats']):
        raise ValueError('Invalid music accent.')
    reviews = data.get('reviews',{})
    if not isinstance(reviews,dict) or any(v not in STATUSES for v in reviews.values()):
        raise ValueError('Invalid review status.')
    decisions = data.get('crashReviews', {})
    if not isinstance(decisions,dict) or any(v not in ('confirmed','ignored') for v in decisions.values()):
        raise ValueError('Invalid crash review history.')
    options = data.get('shortOptions', {})
    check_options(options)
    for key in ('allFlights', 'excludeCrashes'):
        if key in data and type(data[key]) is not bool:
            raise ValueError('Invalid edit setting.')
    if type(data.get('reviewTolerance',0)) not in (int,float) or not 0 <= data.get('reviewTolerance',0) <= 1:
        raise ValueError('Invalid review tolerance.')
    check_energy(data.get('energy', {}))
    history = data.get('cutHistory', [])
    if not isinstance(history,list):
        raise ValueError('Invalid review history.')
    for action in history:
        item = action.get('item') if isinstance(action,dict) else None
        if (not isinstance(item,dict) or not isinstance(item.get('name'),str)
                or type(action.get('exclude')) is not bool
                or type(item.get('start')) is not int or type(item.get('end')) is not int
                or not 0 <= item['start'] < item['end'] <= 2**53
                or not isinstance(item.get('reason',''),str)):
            raise ValueError('Invalid decision in review history.')
    formats = data.get('framing', {})
    if not isinstance(formats, dict):
        raise ValueError('Invalid picture formats.')
    for setting in formats.values():
        check_setting(setting)
    check_compositions(data.get('compositions', {}))
    keys = ('framing','compositions','cutHistory','reviewTolerance','allFlights','excludeCrashes','mode','clips','beats','music','reviews','selected','crashReviews','shortOptions','energy')
    return {key:data[key] for key in keys if key in data}


def check_options(options):
    if not isinstance(options,dict):
        raise ValueError('Invalid short settings.')
    for key,lo,hi in [('count',1,5),('duration',5,60)]:
        value = options.get(key,lo)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f'Short {key} must be a whole number from {lo} to {hi}.')
    if options.get('structure','free') not in STRUCTURES:
        raise ValueError('Unknown short structure.')
    if type(options.get('pace',1)) is not int or options.get('pace',1) not in PACES:
        raise ValueError(f'Pace must be a whole number from 1 to {max(PACES)}.')
    chosen_layouts(options, {})
    switching(options, {})
    if any(type(options.get(k,False)) is not bool for k in ('includeCrashes','diversity','avoidReuse','speed','follow','zoom','contrast')):
        raise ValueError('Invalid short option.')
    identity.check(options)


def read_document(path):
    if path.suffix.lower() not in ('.json','.fpv') or not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError('Choose a .fpv or .json project up to 16 MB.')
    raw = path.read_bytes()
    data = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(data,dict) or 'clips' not in data or 'beats' not in data:
        raise ValueError('This is not an FPV Cut document.')
    if 'format' in data and data['format'] != FORMAT:
        raise ValueError('Unsupported project format.')
    return data, hashlib.sha256(raw).digest()


def subfolder(root, name):
    path = root/name
    if path.resolve() != path or path.is_symlink():
        raise ValueError('Use a regular project subfolder.')
    path.mkdir(exist_ok=True)
    return path


class Document:
    def __init__(self, path, digest=None):
        self.path = path
        self.name = project_name(path.stem)
        self.directory = path.parent
        self.digest = digest

    @classmethod
    def create(cls, parent, name, project, data, version):
        name = project_name(name)
        directory = parent/name
        try:
            directory.mkdir()
        except FileExistsError:
            raise ValueError('This folder already exists. Use Load Project or choose a different name.')
        doc = cls(directory/(name+'.fpv'))
        try:
            subfolder(directory,'.fpv-cut')
            doc.save(project, data, version)
        except Exception:
            # Remove only empty folders from this unsuccessful attempt.
            for path in [directory/'.fpv-cut',directory]:
                try:
                    path.rmdir()
                except OSError:
                    pass
            raise
        return doc

    def info(self):
        return dict(name=self.name, folder=str(self.directory), file=str(self.path))

    def save(self, project, data, version):
        state = validate(data, project.media)
        payload = dict(state,format=FORMAT,version=version,projectName=self.name,sourceFolder=str(project.root))
        payload['reviewSources'] = {name: project.source_id(name)
            for name in {a['item']['name'] for a in state.get('cutHistory', [])} if name in project.paths}
        # Computed edits. Older versions ignore them and drop them on save.
        payload['plans'] = getattr(project,'plans',{})
        raw = json.dumps(payload,ensure_ascii=False,allow_nan=False,indent=2).encode('utf-8')
        if len(raw)>LIMIT:
            raise ValueError('Project exceeds the 16 MB limit.')
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.directory,delete=False) as f:
                tmp = Path(f.name)
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            if self.path.is_symlink() or (self.path.exists() and
                    (not self.digest or read_document(self.path)[1] != self.digest)):
                raise ValueError('Project changed on disk. Reload it before saving again.')
            if self.path.suffix.lower()=='.json':
                # Import on first save, preserving the original and any newer sibling.
                target = self.path.with_suffix('.fpv')
                try:
                    target.touch(exist_ok=False)
                except FileExistsError:
                    raise ValueError('A .fpv project already exists. Open that file to continue.')
                try:
                    os.replace(tmp,target)
                except OSError:
                    target.unlink(missing_ok=True)
                    raise
                self.path = target
            else:
                os.replace(tmp,self.path)
            self.digest = hashlib.sha256(raw).digest()
            project.saved = state
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)

    def proxy(self, source, suffix):
        stat = source.stat()
        key = json.dumps(['proxy-v1',str(source),stat.st_size,stat.st_mtime_ns]).encode()
        return subfolder(self.directory, '.fpv-cut')/(hashlib.sha256(key).hexdigest()+suffix)

    def publish(self, file, shorts=False):
        folder = subfolder(self.directory,'Shorts' if shorts else 'Exports')
        # Render to temporary storage first. Reserve the entire batch before
        # publishing to avoid overwriting any earlier export.
        with tempfile.TemporaryDirectory(dir=folder) as scratch:
            parts, versions = [], [None]
            if shorts:
                with zipfile.ZipFile(file) as bundle:
                    # Keep the number and layout given to each version.
                    versions = [re.search(r'_?(\d+(?:_[a-z]+)*\.(?:mp4|jpg))$',n)[1] for n in bundle.namelist()]
                    for i,entry in enumerate(bundle.infolist(),1):
                        part = Path(scratch)/str(i)
                        with bundle.open(entry) as src, part.open('wb') as dst:
                            shutil.copyfileobj(src,dst)
                        parts.append(part)
            else:
                parts.append(Path(scratch)/'master')
                shutil.copyfile(file,parts[0])
            iteration = 1
            while True:
                base = self.name + (f' ({iteration})' if iteration>1 else '')
                targets = [folder/(base+(f'_{v}' if shorts else '.mp4')) for v in versions]
                reserved = []
                try:
                    for path in targets:
                        path.touch(exist_ok=False)
                        reserved.append(path)
                except OSError as err:
                    for path in reserved:
                        path.unlink(missing_ok=True)
                    if isinstance(err, FileExistsError):
                        iteration += 1
                        continue
                    raise
                try:
                    for part,path in zip(parts,targets):
                        os.replace(part,path)
                except OSError:
                    for path in reserved:
                        path.unlink(missing_ok=True)
                    raise
                return [str(path) for path in targets]
