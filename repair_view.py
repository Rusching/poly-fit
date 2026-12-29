"""Bundle true repair round traces, including rejected alternatives, for offline inspection."""
import argparse
import csv
import gzip
import json
from pathlib import Path

from growth_view import frame, recorded
from pair_export import WEB, encode
from shadows import references, report
from topology_view import source


def first_frame(case):
    """The first 121 states use A/B and C/D as their two shared prefixes."""
    return dict(**source(case.image, case.initial_faces, case.steps),
                refs=references(case.image) if case.kind == 'portrait' else None,
                frames=[frame(case.states[::2])])


def trials(run, condition):
    """Keep the loss of the actual decision separate from each hypothetical candidate."""
    for k, row in enumerate(run['frames']):
        for lane, state in zip(('AB', 'CD') if k <= 120 else 'ABCD', row):
            for event in state['events']:
                if event.get('kind') != 'repair':
                    continue
                attempts = event['attempts']
                common = dict(**condition, method=lane, step=k, faces=state['count'],
                              winner=event['winner'], reason=event['reason'],
                              before=attempts[0]['before']['loss'] if attempts else state['loss'],
                              after=state['loss'])
                for j, a in enumerate(attempts):
                    old, new = a['oldTrace'], a['newTrace']
                    merged = a['merged']['loss']
                    best = new[a['best']]['loss']
                    yield dict(**common, candidate=j, selected=int(j==event['winner']), mode=a['mode'],
                               src0=a['src'][0], src1=a['src'][1], target_face=a['target'],
                               merged=merged, merge_cost=merged-common['before'],
                               split_gain=merged-best, net=common['before']-best,
                               margin=min(p['loss'] for p in old)-best, best=a['best'],
                               **{'old'+str(i):v['loss'] for i,v in enumerate(old)},
                               **{'new'+str(i):v['loss'] for i,v in enumerate(new)})
                if not attempts:
                    yield common


def save_csv(path, rows):
    """Write UTF-8 CSVs with all scenario keys and explicit method names."""
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, list(max(rows, key=len)))
        writer.writeheader()
        writer.writerows(rows)


def export(directory, target, previous=None):
    """Store all runs separately so selecting one only decompresses that experiment."""
    def asset(name):
        return (WEB/name).read_text(encoding='utf-8')

    page = asset('repair.html')
    for sheet in ('growth.css', 'repair.css'):
        page = page.replace(f'<link rel="stylesheet" href="{sheet}">',
                            '<style>'+asset(sheet)+'</style>')
    head, tail = page.split('<script type="module" src="repair.js"></script>')
    files = sorted(directory.glob('portrait_*.npz'))
    if not files:
        raise ValueError('没有实验存档')
    scores, attempts, manifest = [], [], []
    with target.open('w', encoding='utf-8') as f:
        f.write(head)
        for i, path in enumerate(files):
            _, seed, count, start = path.stem.split('_')
            condition = dict(start=int(start), count=int(count), seed=int(seed))
            manifest.append(condition)
            run = recorded(path, prefix=(0, 2))
            attempts.extend(trials(run, condition))
            scores.extend(report(path, 'ABCD'))
            if previous:
                reference = previous/path.name
                scores.extend(r for r in report(reference) if r['method'] != 'G1')
            payload = json.dumps(run, allow_nan=False, separators=(',',':')).encode()
            f.write(f'<script id="case{i}" type="application/octet-stream">')
            f.write(encode(gzip.compress(payload, compresslevel=4, mtime=0))+'</script>\n')
        f.write('<script id="data" type="application/json">'+json.dumps(
            dict(manifest=manifest, scores=scores), separators=(',',':'), allow_nan=False)+'</script>')
        f.write('<script type="module">\n')
        for name in ('views.js','record.js','inspect.js','lineage.js','repair.js'):
            for line in asset(name).splitlines():
                if not line.startswith('import '):
                    f.write(line.removeprefix('export ')+'\n')
        f.write('</script>'+tail)
    save_csv(target.with_name('Repair-Shadows.csv'), scores)
    save_csv(target.with_name('Repair-Trials.csv'), attempts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('runs', type=Path)
    parser.add_argument('html', type=Path)
    parser.add_argument('--previous', type=Path)
    args = parser.parse_args()
    export(args.runs, args.html, args.previous)
