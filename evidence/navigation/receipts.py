import hashlib,json,shutil,sys
from pathlib import Path
out=Path(__file__).resolve().parent
manifest=json.loads((out/'freeze.json').read_bytes())['files']
for path in [*Path('evidence/phase2/runtime').glob('*.json'),Path('evidence/pruner-reliability/leak-200.json')]:
    saved=out/'saved'/path.name
    expected=manifest[path.as_posix()]
    if sys.argv[1]=='save':
        assert hashlib.sha256(path.read_bytes()).hexdigest()==expected
        saved.parent.mkdir(exist_ok=True)
        assert not saved.exists()
        shutil.copyfile(path,saved)
    elif sys.argv[1]=='restore' and path.read_bytes()!=saved.read_bytes():
        assert hashlib.sha256(saved.read_bytes()).hexdigest()==expected
        target=out/'current-test-receipts'/path.name
        target.parent.mkdir(exist_ok=True)
        assert not target.exists()
        shutil.copyfile(path,target)
        shutil.copyfile(saved,path)
        print(path)
