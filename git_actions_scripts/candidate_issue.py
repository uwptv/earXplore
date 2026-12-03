"""Step 1.5 of the update pipeline: turn screened.csv into the text of a GitHub issue.

The issue lists every candidate as a checkbox, grouped by the LLM's decision
(include, unsure, exclude). The supervisor ticks the papers to include; step 2
reads the ticked DOIs back from the issue (see ticked_dois).

Usage:
  python git_actions_scripts/candidate_issue.py screened.csv --out issue.md
  python git_actions_scripts/candidate_issue.py --selfcheck

Writes nothing when screened.csv has no candidates, so the workflow can skip the issue.
"""
import argparse
import re

import pandas as pd

GROUPS = [('include', 'Include'), ('unsure', 'Unsure'), ('exclude', 'Exclude')]
MAX_BODY = 60000  # GitHub allows 65536 characters per issue body
DOI_LINK = re.compile(r'^\s*- \[[xX]\] .*?\(https://doi\.org/([^)\s]+)\)', re.M)


def esc(text):
    """Keep titles and reasons from being read as Markdown or HTML."""
    return re.sub(r'([\\`*_\[\]<>#|])', r'\\\1', ' '.join(str(text).split()))


def line(row, with_reason=True):
    meta = ', '.join(v for v in (esc(row['venue']), row['date']) if v)
    link = (f'[{row["doi"]}](https://doi.org/{row["doi"]})' if row['doi']
            else f'{row["url"]} (no DOI, cannot be extracted automatically)')
    text = f'- [ ] **{esc(row["title"])}** ({meta}) · {link}'
    if row.get('similar_to'):
        text += f'\n  ⚠️ similar title to corpus study {row["similar_to"]}'
    if with_reason and row['reason']:
        location = f' *Location guess: {esc(row["location_guess"])}*' if row.get('location_guess') else ''
        text += f'\n  > {esc(row["reason"])}{location}'
    return text


def body(df, with_reasons=True):
    counts = ', '.join(f'{n} from {source}' for source, n in df['source'].value_counts().items())
    parts = [f'**{len(df)} new candidates** ({counts}), screened by the LLM against the inclusion criteria.',
             '',
             'Tick every paper that should go into EarXplore, whatever the LLM decided, '
             'then add the label **`accepted`** to this issue.']
    for decision, heading in GROUPS:
        group = df[df['decision'] == decision]
        if group.empty:
            continue
        lines = [line(row, with_reasons or decision != 'exclude') for _, row in group.iterrows()]
        if decision == 'exclude':  # collapsed: usually the largest and least interesting group
            parts += ['', f'<details><summary><b>{heading} ({len(group)})</b></summary>', '', *lines, '', '</details>']
        else:
            parts += ['', f'### {heading} ({len(group)})', '', *lines]
    return '\n'.join(parts) + '\n'


def render(df):
    text = body(df)
    # ponytail: on a huge backfill, drop the exclude reasons first; split into several issues if ever needed
    return text if len(text) <= MAX_BODY else body(df, with_reasons=False)[:MAX_BODY]


def ticked_dois(issue_body):
    """The DOIs of the ticked checkboxes, for step 2."""
    return [doi.lower() for doi in DOI_LINK.findall(issue_body)]


def selfcheck():
    df = pd.DataFrame([
        dict(source='ACM-DL', doi='10.1145/1', title='Ear *Taps*', venue='CHI', date='2026-11-01',
             url='', similar_to='', decision='include', reason='Touch on the earbud.', location_guess='Ear and Earable'),
        dict(source='ACM-DL', doi='10.1145/2', title='Hearing aids', venue='', date='2026-11-02',
             url='', similar_to='', decision='exclude', reason='No interaction.', location_guess=''),
        dict(source='Springer', doi='', title='No DOI paper', venue='', date='', url='https://x.org/1',
             similar_to='12', decision='unsure', reason='', location_guess=''),
    ])
    text = render(df)
    assert '**3 new candidates** (2 from ACM-DL, 1 from Springer)' in text
    assert text.index('### Include') < text.index('### Unsure') < text.index('<summary><b>Exclude')
    assert r'Ear \*Taps\*' in text and 'similar title to corpus study 12' in text
    assert 'no DOI, cannot be extracted' in text
    assert ticked_dois(text) == []
    ticked = text.replace('- [ ] **Ear', '- [x] **Ear').replace('- [ ] **Hearing', '- [X] **Hearing')
    assert ticked_dois(ticked) == ['10.1145/1', '10.1145/2']
    assert len(render(pd.concat([df] * 400))) <= MAX_BODY
    print('self-check ok')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('screened', nargs='?', help='screened.csv from screen_candidates.py')
    parser.add_argument('--out', default='issue.md')
    parser.add_argument('--selfcheck', action='store_true')
    args = parser.parse_args()
    if args.selfcheck or not args.screened:
        selfcheck()
        raise SystemExit
    screened = pd.read_csv(args.screened, dtype=str, keep_default_na=False)
    if screened.empty:
        print('no candidates, no issue')
        raise SystemExit
    with open(args.out, 'w', encoding='utf-8') as f:
        f.write(render(screened))
    print(f'{len(screened)} candidates written to {args.out}')
