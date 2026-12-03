"""Import a trusted analysis module without executing its code."""
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import uuid
import zipfile
from .registry import load_manifest

def import_analysis_module(path, folder, approve):
    path,folder=Path(path),Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    if path.suffix.lower()=='.py':
        dest=folder/path.name
        if dest.exists():raise ValueError(f'Already installed: {dest}')
        shutil.copy2(path,dest)
        return dest
    with tempfile.TemporaryDirectory(prefix='spm-module-') as tmp:
        root=Path(tmp)
        if path.suffix.lower()=='.zip':
            with zipfile.ZipFile(path) as archive:
                infos=archive.infolist()
                if len(infos)>5000 or sum(i.file_size for i in infos)>200*1024*1024:
                    raise ValueError('Module archive is too large.')
                for info in infos:
                    name=info.filename.replace('\\','/')
                    p=PurePosixPath(name)
                    if p.is_absolute() or '..' in p.parts or any(':' in part for part in p.parts):
                        raise ValueError('Unsafe ZIP path.')
                    if stat.S_ISLNK(info.external_attr>>16):
                        raise ValueError('ZIP symlinks are not supported.')
                    target=root.joinpath(*p.parts)
                    if info.is_dir():target.mkdir(parents=True,exist_ok=True);continue
                    target.parent.mkdir(parents=True,exist_ok=True)
                    with archive.open(info) as src,target.open('xb') as dst:shutil.copyfileobj(src,dst)
            manifests=list(root.rglob('module.json'))
            if len(manifests)!=1:raise ValueError('ZIP must contain exactly one module.json.')
            source=manifests[0].parent
        elif path.name=='module.json':
            source=path.parent
        else:
            raise ValueError('Choose module.json, a ZIP archive, or a Python script.')
        mod=load_manifest(source/'module.json')
        dest=folder/mod.id
        if dest.exists() and not approve(dest):return None
        stage=folder.parent/f'.module-stage-{uuid.uuid4().hex}'
        backup=None
        try:
            shutil.copytree(source,stage)
            load_manifest(stage/'module.json')
            if dest.exists():
                backup=folder.parent/'module_backups'/f'{mod.id}-{uuid.uuid4().hex}'
                backup.parent.mkdir(parents=True,exist_ok=True)
                dest.rename(backup)
            stage.rename(dest)
        except Exception:
            if backup is not None and backup.exists() and not dest.exists():backup.rename(dest)
            raise
        finally:
            if stage.exists():shutil.rmtree(stage)
        return dest
