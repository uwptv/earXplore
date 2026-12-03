"""BibTeX parsing shared by app.py and the update scripts.

No Flask here, so git_actions_scripts/update_similarity_matrices_and_author_connections.py
can use the same parser as the app without installing the web app's dependencies.
"""
import re
import unicodedata


# One BibTeX entry: the citation key up to the first comma, then the fields up
# to the closing brace in column 0
_BIBTEX_ENTRY = re.compile(r'^@\w+\s*\{\s*([^,]+),(.*?)^\}', re.M | re.S)

# BibTeX field -> the data column name the rest of the app already uses
BIBTEX_COLUMNS = {
    "keywords": "Keywords",
    "author": "Authors",
    "url": "Study Link",
    "title": "Title",
    "abstract": "Abstract",
    "numpages": "Pages",  # falls back to the length of the `pages` range
}


# BibTeX accent commands -> Unicode combining marks, e.g. {\"o} -> ö
_BIBTEX_ACCENTS = {
    '"': "\u0308", "'": "\u0301", "`": "\u0300", "^": "\u0302", "~": "\u0303",
    "=": "\u0304", ".": "\u0307", "c": "\u0327", "v": "\u030c", "u": "\u0306",
    "H": "\u030b",
}

def _unescape_bibtex(value):
    """Turn BibTeX markup into the plain text the frontend displays.

    Handles accent commands (``Tr{\\"o}ster`` -> ``Tröster``), escaped
    characters (``94.7\\%`` -> ``94.7%``) and the braces used to protect
    capitalisation (``{Earphone}`` -> ``Earphone``).
    """
    # Accents written as \"o, \"{o} or \c{c}
    value = re.sub(r'\\([\"\'`^~=.])\{?(\w)\}?',
                   lambda m: m.group(2) + _BIBTEX_ACCENTS[m.group(1)], value)
    value = re.sub(r'\\([cvuH])\{(\w)\}',
                   lambda m: m.group(2) + _BIBTEX_ACCENTS[m.group(1)], value)
    value = value.replace(r'\l{}', 'ł').replace(r'\L{}', 'Ł')
    for escaped in ('&', '%', '_', '$', '#'):
        value = value.replace('\\' + escaped, escaped)
    value = value.replace('{', '').replace('}', '')
    return unicodedata.normalize('NFC', ' '.join(value.split()))

def _format_authors(value):
    """``Last, First and Last, First`` -> ``First Last, First Last``.

    Matches the format the CSV used, which the token-search filter and the
    study modal both expect.
    """
    names = []
    for name in value.split(' and '):
        name = name.strip()
        if ',' in name:
            last, first = name.split(',', 1)
            name = f"{first.strip()} {last.strip()}".strip()
        if name:
            names.append(name)
    return ', '.join(names)

def _format_keywords(value):
    """Normalise to comma-separated — a third of the entries use IEEE-style
    semicolons, which the token-search and other-threshold filters do not split
    on."""
    parts = [part.strip() for part in value.replace(';', ',').split(',')]
    return ', '.join(part for part in parts if part)

def _page_count(numpages, pages):
    """``numpages`` as an int, else the length of a ``473–480`` page range,
    else ``''`` (left out, so the study shows as N/A)."""
    if numpages.strip().isdigit():
        return int(numpages)
    page_range = re.fullmatch(r'\s*(\d+)\s*[-–—]+\s*(\d+)\s*', pages)
    if page_range:
        return int(page_range.group(2)) - int(page_range.group(1)) + 1
    return ''

def load_bibtex_metadata(path):
    """Parse the BibTeX file into ``{ID: {column: value}}``.

    The entry key's leading number is the study ID, so ``@article{7_simpson_2008``
    supplies the metadata for ID 7. Returns an empty dict when the file is
    missing or unreadable, which leaves the CSV values untouched.
    """
    # ponytail: assumes one field per line and no nested @-entries, which holds
    # for this file. Swap in bibtexparser if the format ever gets hairier.
    try:
        with open(path, encoding='utf-8') as f:
            raw = f.read()
    except (OSError, UnicodeDecodeError):
        return {}

    metadata = {}
    for entry in _BIBTEX_ENTRY.finditer(raw):
        study_id = entry.group(1).strip().split('_')[0]
        if not study_id.isdigit():
            continue
        fields = {}
        for field, raw_value in re.findall(r'^\s*(\w+)\s*=\s*\{(.*)\}\s*,?\s*$',
                                           entry.group(2), re.M):
            field = field.lower()
            if field in BIBTEX_COLUMNS or field == 'pages':
                fields[field] = _unescape_bibtex(raw_value)

        row = {}
        for field, column in BIBTEX_COLUMNS.items():
            value = fields.get(field, '')
            if field == 'author':
                value = _format_authors(value)
            elif field == 'keywords':
                value = _format_keywords(value)
            elif field == 'numpages':
                value = _page_count(value, fields.get('pages', ''))
            # Fields the entry does not define are left out, so the CSV value
            # survives — a few entries have no abstract or keywords.
            if value:
                row[column] = value
        metadata[study_id] = row

    return metadata
