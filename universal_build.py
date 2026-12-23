# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a Universal 2 Camera-BW application in an isolated Python environment."""
from pathlib import Path
import sys, subprocess, zipfile, plistlib
from app_info import NAME, VERSION, BUNDLE_ID
from importlib.metadata import distribution
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parent
WORK=ROOT/'tmp/universal'
APP=WORK/'dist'/(NAME+'.app')
PY=WORK/'env/bin/python'
PROBE=WORK/'camera41_raw_probe'
PINS=['pypdf==6.18.1','pyinstaller==6.22.3','pyinstaller-hooks-contrib==2026.11','pyobjc-framework-Cocoa==13.0',
      'pyobjc-core==13.0','tifffile==2026.9.20','macholib==1.16.4','packaging==26.4',
      'altgraph==0.17.5','setuptools==84.2.1']


def run(*args):
    subprocess.run(args,check=True)


def output(*args):
    return subprocess.check_output(args,text=True).strip()


def combine(a,b,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    run('lipo','-create',a,b,'-output',dest)
    run('codesign','--force','--sign','-',dest)


def prepare():
    if Path(sys.prefix)!=WORK/'env':
        raise RuntimeError('Run build_dmg.sh to create the isolated build environment.')
    run(PY,'-m','pip','install','--only-binary=:all:',*PINS)
    wheels=[]
    for arch,platform in [('arm64','macosx_11_0_arm64'),('x86_64','macosx_10_13_x86_64')]:
        folder=WORK/platform
        run(PY,'-m','pip','download','--only-binary=:all:','--no-deps','--platform',platform,
            '-d',folder,'numpy==2.3.2','pillow==12.3.0')
        pair=[]
        for pkg in ('numpy-2.3.2','pillow-12.3.0'):
            wheel,=folder.glob(f'{pkg}-cp313-cp313-*{arch}.whl')
            pair.append(wheel)
        wheels.append(pair)
    run(PY,'-m','pip','install','--no-deps','--force-reinstall',*wheels[0])
    site=WORK/'env/lib/python3.13/site-packages'
    with TemporaryDirectory(dir=WORK) as tmp:
        for arm,intel in zip(*wheels):
            with zipfile.ZipFile(intel) as z:
                for name in z.namelist():
                    if name.endswith(('.so','.dylib')):
                        other=z.extract(name,tmp)
                        merged=Path(tmp)/'combined'/name
                        combine(site/name,other,merged)
                        merged.replace(site/name)
    combine(ROOT/'tools/bin/camera41_raw_probe_arm64', ROOT/'tools/bin/camera41_raw_probe_x86_64',PROBE)
    for arch in ('arm64','x86_64'):
        run('arch','-'+arch,PY,'-c','import numpy, AppKit, tifffile, PIL.Image; print(numpy.__version__)')


def build():
    files=[(ROOT/'assets/heif-915.u16be','assets'),(ROOT/'assets/Camera-BW.icns','assets'),(ROOT/'VERSION','.'),(ROOT/'LICENSE','Notices'),
           (ROOT/'third_party/licenses','Notices/third-party')]
    for pkg in ['numpy','pillow','pyobjc-core','pyobjc-framework-Cocoa','tifffile','pypdf','pyinstaller']:
        dist=distribution(pkg)
        for file in dist.files or []:
            if '.dist-info/' in str(file) and file.name.upper().startswith(('LICENSE','NOTICE','COPYING')):
                files.append((dist.locate_file(file),'Notices/'+pkg))
    args=[]
    for path,folder in files:
        args.extend(['--add-data',f'{path}:{folder}'])
    run(PY,'-m','PyInstaller','--noconfirm','--windowed','--target-architecture','universal2',
        '--name',NAME,'--osx-bundle-identifier',BUNDLE_ID,'--paths',ROOT,
        '--workpath',WORK/'build','--distpath',WORK/'dist','--specpath',WORK,
        '--icon',ROOT/'assets/Camera-BW.icns','--add-binary',f'{PROBE}:tools/bin',*args,ROOT/'main.py')
    plist=APP/'Contents/Info.plist'
    info=plistlib.loads(plist.read_bytes())
    info.update(CFBundleVersion=VERSION,CFBundleShortVersionString=VERSION,
                CFBundleDisplayName=NAME,LSMinimumSystemVersion='13.0',
                NSHumanReadableCopyright='Christer Törnkvist · GPL 3')
    plist.write_bytes(plistlib.dumps(info))
    run('codesign','--force','--sign','-',APP)
    run('codesign','--verify','--deep','--strict',APP)


if __name__=='__main__':
    prepare()
    build()
