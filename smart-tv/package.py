"""Package the two TV apps and verify the actual files in each archive."""

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / 'release'
VERSION = dict(line.split(' = ') for line in (ROOT.parent / 'apple-tv/Version.xcconfig')
               .read_text().splitlines() if line)['MARKETING_VERSION']


def check(ok, message):
    if not ok:
        raise SystemExit(message)


def publish(path, name):
    OUT.mkdir(exist_ok=True)
    target = OUT / ('JohnFLIX-' + name)
    shutil.copyfile(path, target)
    checksum = sha256(target.read_bytes()).hexdigest()
    Path(str(target) + '.sha256').write_text(f'{checksum}  {target.name}\n')
    print(target.name, checksum)


def payload(app):
    files = {f.relative_to(app).as_posix(): f.read_bytes() for f in app.rglob('*') if f.is_file()}
    check({'index.html', 'app.js', 'app.css', 'art/lume.webp', 'icon.png'} <= files.keys(), 'Incomplete app')
    return files


def samsung(work):
    app = ROOT / 'dist/Tizen'
    files = payload(app)
    config = ET.fromstring(files['config.xml'])
    check(config.attrib['version'] == VERSION, 'Rebuild Tizen first')
    profile = os.environ.get('TIZEN_PROFILE')
    if profile:
        # Never import a key into the checkout. Only use an existing SDK profile.
        source = work / 'JohnFLIX'
        shutil.copytree(app, source)
        subprocess.run(['tizen', 'package', '-t', 'wgt', '-s', profile, '-o', str(work),
                        '--', str(source)], check=True)
        package, = work.glob('*.wgt')
    else:
        package = work / 'unsigned.wgt'
        with ZipFile(package, 'w', compression=ZIP_DEFLATED) as archive:
            for name, data in sorted(files.items()):
                archive.writestr(name, data)
    with ZipFile(package) as archive:
        check(archive.testzip() is None, 'Invalid widget')
        check(all(archive.read(k) == v for k, v in files.items()), 'Widget payload mismatch')
        if profile:
            for sig in ['author-signature.xml', 'signature1.xml']:
                check(ET.fromstring(archive.read(sig)).tag.endswith('Signature'), 'Missing signature')
    if not profile:
        print('TIZEN_PROFILE unset. Samsung development archive only. Device signing is required.')
    suffix = '' if profile else '-unsigned'
    return package, f'Tizen-{VERSION}{suffix}.wgt'


def lg(work):
    app = ROOT / 'dist/webOS'
    files = payload(app)
    info = json.loads(files['appinfo.json'])
    check(info['version'] == VERSION, 'Rebuild webOS first')
    if not shutil.which('ares-package'):
        raise SystemExit('Install @webos-tools/cli@3.2.6 first. See smart-tv/README.md.')
    subprocess.run(['ares-package', '--no-minify', '-o', str(work), str(app)], check=True)
    package, = work.glob('*.ipk')
    compressed = subprocess.check_output(['ar', 'p', str(package), 'data.tar.gz'])
    with tarfile.open(fileobj=BytesIO(compressed), mode='r:gz') as archive:
        base = 'usr/palm/applications/' + info['id'] + '/'
        for name, content in files.items():
            check(archive.extractfile(base + name).read() == content, 'IPK mismatch in ' + name)
    return package, f'webOS-{VERSION}.ipk'


if __name__ == '__main__':
    with TemporaryDirectory() as tmp:
        bundles = [lg(Path(tmp)), samsung(Path(tmp))]
        for package, name in bundles:
            publish(package, name)
