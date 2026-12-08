from pathlib import Path
import sys
import shutil

root = Path(sys.argv[1]).resolve()
tag = sys.argv[2]
here = Path(__file__).resolve().parent
shutil.copyfile(here / 'desktop_updater.py', root / 'utils' / 'updater.py')
shutil.copyfile(here / 'test_desktop_updater.py', root / 'tests' / 'test_updater.py')
(root / 'utils' / 'build_version.py').write_text('BUILD_TAG = ' + repr(tag) + '\n', encoding='utf-8')

def replace(path, old, new):
    p = root / path
    text = p.read_text(encoding='utf-8')
    if text.count(old) != 1:
        raise RuntimeError(f'Unexpected source for {path}: {old!r}')
    p.write_text(text.replace(old, new, 1), encoding='utf-8')

replace('main.py', "    args = parser.parse_args()\n    base = application_base()", """    parser.add_argument('--skip-update', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--apply-update', nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.apply_update:
        from utils.updater import apply_update
        return apply_update(*args.apply_update)
    base = application_base()""")
replace('main.py', '    App(root, base)', """    if not args.skip_update:
        from utils.updater import startup_update
        if startup_update(root, base):
            root.destroy()
            return 0
    App(root, base)""")
replace('ui/main_window.py', 'FiveM Tire Detection Pro | 0.1.5', 'FiveM Tire Detection Pro | 0.1.6')
print('Desktop updater installed; build tag:', tag)
