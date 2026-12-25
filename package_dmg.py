# SPDX-License-Identifier: GPL-3.0-or-later
"""Audit both architectures and assemble the disk image without user data."""
import hashlib
import re
import shutil
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from universal_build import ROOT, WORK, APP, NAME, VERSION, run, output


def audit(app):
    run('codesign','--verify','--deep','--strict',app)
    binaries=[]
    for f in app.rglob('*'):
        if f.is_symlink():
            if not f.resolve(strict=True).is_relative_to(app):
                raise ValueError(f'External link {f}')
        elif f.is_file():
            with f.open('rb') as stream:
                magic=stream.read(4).hex()
            if magic in ('cafebabe','cafebabf','cffaedfe','feedfacf','bebafeca','bfbafeca','feedface','cefaedfe'):
                binaries.append(f)
    if not binaries:
        raise ValueError('No Mach-O files found')
    for f in binaries:
        if set(output('lipo','-archs',f).split())!={'arm64','x86_64'}:
            raise ValueError(f'Not universal: {f}')
    for arch in ['arm64','x86_64']:
        data=output('otool','-arch',arch,'-l',*binaries)
        minima=re.findall(r'\bminos\s+([\d.]+)|LC_VERSION_MIN_MACOSX\s+cmdsize \d+\s+version ([\d.]+)',data)
        highest=max(tuple(map(int,(a or b).split('.'))) for a,b in minima)
        print(arch,len(binaries),'files, highest minimum macOS',highest,flush=True)
        if highest>(13,0,0):
            raise ValueError('Unsupported macOS target')
        for dep in output('otool','-arch',arch,'-L',*binaries).splitlines():
            if dep.startswith('\t') and not dep.strip().startswith(('/System/Library/','/usr/lib/','@')):
                raise ValueError(dep)


def sources(target):
    # Include exactly the release files, including all modules and tests.
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
        for name in (ROOT/'MANIFEST.txt').read_text().splitlines():
            if name:
                z.write(ROOT/name,name)


def package():
    audit(APP)
    release=ROOT/'dist'
    release.mkdir(exist_ok=True)
    target=release/f'Camera-BW-{VERSION}-Universal.dmg'
    with TemporaryDirectory(dir=WORK) as tmp:
        stage=Path(tmp)/'volume'
        stage.mkdir()
        (stage/'Applications').symlink_to('/Applications')
        run('ditto',APP,stage/APP.name)
        shutil.copyfile(ROOT/'INSTALL.txt',stage/'Install.txt')
        docs=stage/'Documentation'
        docs.mkdir()
        shutil.copyfile(ROOT/'README.md',docs/'User Guide.txt')
        shutil.copyfile(ROOT/'docs/Camera-BW-User-Guide.pdf',docs/'User Guide.pdf')
        shutil.copyfile(ROOT/'LICENSE',docs/'GPL-3.txt')
        for name in ['INSTALL.md','PYTHON_ENVIRONMENT.md','CHANGELOG.md','LICENSE_NOTICE.md']:
            shutil.copyfile(ROOT/name,docs/name)
        sources(docs/'Camera-BW-source.zip')
        img=Path(tmp)/target.name
        run('hdiutil','create','-quiet','-volname',f'{NAME} {VERSION}','-fs','HFS+','-format','UDZO','-srcfolder',stage,img)
        run('hdiutil','verify','-quiet',img)
        mount=Path(tmp)/'mounted'
        run('hdiutil','attach','-quiet','-readonly','-nobrowse','-mountpoint',mount,img)
        try:
            run('codesign','--verify','--deep','--strict',mount/APP.name)
            if (mount/'Applications').readlink()!=Path('/Applications'):
                raise ValueError('Applications shortcut missing')
        finally:
            run('hdiutil','detach','-quiet',mount)
        img.replace(target)
    with target.open('rb') as stream:
        digest=hashlib.file_digest(stream,'sha256').hexdigest()
    target.with_suffix('.dmg.sha256').write_text(f'{digest}  {target.name}\n')
    stable=release/'Camera-BW-Universal.dmg'
    with TemporaryDirectory(dir=release) as folder:
        copy=Path(folder)/stable.name
        shutil.copyfile(target,copy)
        copy.replace(stable)
    print(target,stable,sep='\n')


if __name__=='__main__':
    package()
