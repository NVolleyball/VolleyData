"""从固定 Git 版本重建运行副本，补丁只应用于模块内部。"""
import io
from pathlib import Path
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCES = {
    'spot': ('spot', 'bbaa249c285c6bc133b091e50e6da2bf4ed42a39'),
    'analytics': ('volleyball_analytics/src/ml_manager', '18f7bc9b0670cb0bf89484d2be351bd1a9c8538c'),
}


def main():
    for name, (relative, revision) in SOURCES.items():
        repo = ROOT / 'external-data/temporal_events/repos' / relative
        dest = HERE / '_upstream' / ('spot' if name == 'spot' else 'ml_manager')
        if dest.exists():
            raise SystemExit(f'{dest} 已存在；请先移走需要保留的改动，再重建。')
        payload = subprocess.check_output(['git', '-C', str(repo), 'archive', revision])
        dest.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
            archive.extractall(dest)
        subprocess.run(['git', 'apply', '--unsafe-paths', '--directory', str(dest),
                        str(HERE / 'patches' / f'{name}.patch')], check=True)
        print(f'{name}: {revision} -> {dest}')


if __name__ == '__main__':
    main()
