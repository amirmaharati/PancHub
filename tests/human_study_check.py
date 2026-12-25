"""Check the human study curation JSON, generated CSV/page, and integration."""
import csv
import json
import pathlib
import re
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).resolve().parents[1]
data = json.loads((ROOT / 'data/human_study_annotations.json').read_text(encoding='utf-8'))
rows = data['studies']
assert len(rows) == len({r['GEO series'] for r in rows}) == 132
assert sum(r['PancHub records'] for r in rows) == data['original_workbook_record_sum'] == 7408
assert sum(len(r['Evidence']) for r in rows) == 746
assert len(data['errors']) == 15 and all(r['Resolution'] for r in data['errors'])
assert len(data['overlaps']) == 20
assert len({a for r in rows for a in r['Accessions']}) == data['unique_accessions'] == 194
assert sum(r['Please check'] == 'Yes' for r in rows) == 34
assert all(r['Review status'] != 'Imported; not independently verified' for r in rows if r['Please check']=='Yes')
assert all(r['PancHub records'] == r['Unique human patient-labeled GEO records in catalog snapshot'] for r in rows)
assert all(r['Review source'] for r in rows if r['Review status'] != 'Imported; not independently verified')
assert all(all(re.fullmatch(r'GSE\d+',a) for a in r['Accessions']) for r in rows)
assert all('Not reported' not in r['Review status'] for r in rows)
with (ROOT/'data/human_study_annotations.csv').open(encoding='utf-8-sig',newline='') as f:
    exported=list(csv.DictReader(f))
assert len(exported)==len(rows) and [r['GEO series'] for r in exported]==[r['GEO series'] for r in rows]
assert all(r['Follow-up paper search'] for r in exported)
class Parser(HTMLParser):
    def __init__(self):
        super().__init__();self.cards=[];self.href=[];self.ids=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=='article' and attrs.get('class')=='study':self.cards.append(attrs)
        if attrs.get('href'):self.href.append(attrs['href'])
        if attrs.get('id'):self.ids.append(attrs['id'])
parser=Parser();parser.feed((ROOT/'human-studies.html').read_text(encoding='utf-8'))
assert len(parser.cards)==132
assert len(parser.ids)==len(set(parser.ids))
assert parser.cards[0]['data-accessions']=='GSE60407'
assert sum('GSE276213' in c['data-accessions'].split() for c in parser.cards)==2
assert sum(c['data-status']=='Unresolved' for c in parser.cards)==7
assert 'data/human_study_annotations.csv' in parser.href and 'data/human_study_annotations.json' in parser.href
for href in parser.href:
    if not href.startswith(('#','https://','http://')):assert (ROOT/href).is_file(),href
index=(ROOT/'index.html').read_text(encoding='utf-8')
assert 'href="human-studies.html"' in index and 'function humanStudyLink(entry)' in index
print('Passed: 132 studies; 746 evidence rows; 194 accessions; 7,408 record reconciliation; 15 corrections; 20 overlaps; export and page links.')
