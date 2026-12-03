"""Non-destructive copy of a scan selection into an existing or new folder."""
from pathlib import Path
from datetime import datetime
import filecmp
import json
import shutil
import tempfile
import os

def copy_selection(files, destination, source, collision='skip'):
    if collision not in ('skip','rename','replace'):
        raise ValueError('Unknown collision policy')
    destination=Path(destination)
    destination.mkdir(parents=True,exist_ok=True)
    manifest_path=destination/'scan_recap.json'
    old={}
    if manifest_path.exists():
        old=json.loads(manifest_path.read_text(encoding='utf-8'))
        if not isinstance(old,dict) or old.get('format')!='spm-studio-scan-recap-v1':
            raise ValueError('Existing scan_recap.json has an unexpected format; not modified.')
    names=list(old.get('scans',[]))
    report={'copied':0,'skipped':0,'renamed':0,'failed':[]}
    for file in map(Path,files):
        target=destination/file.name
        temporary=None
        try:
            if target.resolve()==file.resolve() or (target.is_file() and filecmp.cmp(file,target,shallow=False)):
                report['skipped']+=1
                if target.name not in names:names.append(target.name)
                continue
            renamed=False
            if target.exists():
                if collision=='skip':
                    report['skipped']+=1;continue
                if collision=='rename':
                    i=2
                    while target.exists():
                        target=destination/f'{file.stem}_{i}{file.suffix}';i+=1
                    renamed=True
            fd,tmp=tempfile.mkstemp(dir=destination,prefix='.recap-')
            os.close(fd);temporary=Path(tmp)
            shutil.copy2(file,temporary)
            if collision!='replace' and target.exists():
                report['skipped']+=1;continue
            os.replace(temporary,target);temporary=None
            if target.name not in names:names.append(target.name)
            report['copied']+=1
            report['renamed']+=int(renamed)
        except OSError as exc:
            report['failed'].append(f'{file}: {exc}')
        finally:
            if temporary is not None:temporary.unlink(missing_ok=True)
    old.update(format='spm-studio-scan-recap-v1',source_folder=old.get('source_folder',str(source)),
               exported=datetime.now().isoformat(timespec='seconds'),scans=names)
    fd,tmp=tempfile.mkstemp(dir=destination,prefix='.manifest-')
    os.close(fd);temporary=Path(tmp)
    try:
        temporary.write_text(json.dumps(old,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
        os.replace(temporary,manifest_path)
    finally:
        temporary.unlink(missing_ok=True)
    return report
