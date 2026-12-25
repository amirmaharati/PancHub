"""Build the offline human-study curation page and downloadable study CSV.

Source: data/human_study_annotations.json. Run from any directory:
  python tools/build_human_studies.py
The curation is a study-level review layer, not a replacement for sample-level labels.
"""
import csv
import html
import json
import pathlib
import re
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / 'data' / 'human_study_annotations.json'
DATASET_PAGE = ROOT / 'human-studies.html'
CSV = ROOT / 'data' / 'human_study_annotations.csv'

def esc(value):
    return html.escape(str(value or ''), quote=True)

def link(label, url):
    if not url or not str(url).startswith(('https://', 'http://')):
        return esc(label)
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>'

def csv_value(value):
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False)
    value = '' if value is None else str(value)
    return "'" + value if value[:1] in ('=', '+', '-', '@', '\t', '\r') else value

def options(values):
    return '<option value="">All</option>' + ''.join(f'<option value="{esc(v)}">{esc(v)}</option>' for v in sorted(set(values)))

def main():
    data = json.loads(DATA.read_text(encoding='utf-8'))
    rows = data['studies']
    if len(rows) != len({r['GEO series'] for r in rows}):
        raise ValueError('Duplicate study identifiers')
    fields = [k for k in rows[0] if k != 'Evidence']
    with CSV.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: csv_value(row.get(key)) for key in fields})

    cards = []
    display = [
        ('Treatment before sampling','Treatment before sampling'),
        ('Treatment regimens','Regimens'),
        ('Drugs or treatment named','Named treatment'),
        ('Treatment setting','Treatment setting'),
        ('Biopsy or resection','Collection method'),
        ('Collection details','Collection details'),
        ('Paired specimens','Paired specimens'),
        ('What is paired','Pairing details'),
        ('Number of patients','Patients / donors'),
        ('Number of specimens','Specimens / libraries'),
        ('Tissue preservation','Preservation'),
        ('Preservation details','Preservation details'),
        ('Overlapping cohorts','Cohort overlap'),
        ('Cell-level annotations','Cell-level annotations'),
        ('Where the annotations are','Annotation location'),
        ('Sources read','Sources in supplied workbook'),
        ('Follow-up paper search','Follow-up source search'),
    ]
    for i, row in enumerate(rows, 1):
        accessions = row['Accessions']
        id_ = f'study-{i}'
        source_links = ' · '.join(link(a, 'https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc='+a) for a in accessions)
        if row.get('Paper link'):
            source_links += ' · ' + link('Paper in workbook', row['Paper link'])
        pmids = re.findall(r'\d+', str(row.get('PubMed ID') or ''))
        if pmids and row.get('PubMed ID') != 'None linked':
            source_links += ' · ' + ' · '.join(link('PMID '+p, 'https://pubmed.ncbi.nlm.nih.gov/'+p+'/') for p in pmids)
        if row.get('Follow-up source candidate'):
            source_links += ' · ' + link('Follow-up source', row['Follow-up source candidate'])
        if row.get('Review source'):
            source_links += ' · ' + link('Review source', row['Review source'])
        fields_html = ''.join(f'<div><dt>{esc(label)}</dt><dd>{esc(row.get(k))}</dd></div>' for k,label in display)
        old = row['Original values']
        changed = ''
        if old:
            changed = '<details class="original"><summary>Revised fields and original values</summary><ul>' + ''.join(
                f'<li><strong>{esc(k)}</strong>: {esc(v)} → {esc(row.get(k))}</li>' for k,v in old.items())+'</ul></details>'
        ev = ''.join(f'<tr><td>{esc(e["Annotation"])}</td><td>{esc(e["Text that supports it"])}</td><td>{esc(e["Where the text is"])}</td><td>{link("Source",e["Link"])}</td></tr>' for e in row['Evidence'])
        evidence = f'<details><summary>Evidence from workbook ({len(row["Evidence"])})</summary><div class="scroll"><table><thead><tr><th>Field</th><th>Evidence text / basis</th><th>Location</th><th>Source</th></tr></thead><tbody>{ev}</tbody></table></div></details>'
        flags = ' · originally flagged' if row['Please check']=='Yes' else ''
        cards.append(f'''<article class="study" id="{id_}" data-accessions="{esc(' '.join(accessions))}" data-treatment="{esc(row['Treatment before sampling'])}" data-status="{esc(row['Review status'])}" data-preservation="{esc(row['Tissue preservation'])}" data-annotation="{esc(row['Cell-level annotations'])}" data-flag="{esc(row['Please check'])}">
<header><div><div class="accessions">{source_links}</div><h3>{esc(row['Title'])}</h3></div><span class="state" data-status="{esc(row['Review status'])}">{esc(row['Review status'])}{flags}</span></header>
<p class="review"><strong>Review:</strong> {esc(row['Review note'])}</p>
<div class="counts"><span><strong>{esc(row['PancHub records'])}</strong> patient-labeled catalog records at snapshot</span><span><strong>{esc(row['Number of patients'])}</strong> patients/donors</span><span><strong>{esc(row['Treatment before sampling'])}</strong> treatment status</span></div>
<details class="annotation"><summary>All curated annotations</summary><dl>{fields_html}</dl><p><strong>Original workbook note:</strong> {esc(row['Notes'])}</p>
<p><strong>Record-count scope:</strong> {esc(', '.join(row['Record count accessions']))}. Matched {row['Unique human patient-labeled GEO records in catalog snapshot']} unique GSMs; parent accessions shared between rows are not counted twice.</p>{changed}{evidence}</details></article>''')

    fixes = ''.join(f'''<tr><td>{esc(x['GEO series'])}</td><td>{esc(x['Field'])}</td><td>{esc(x['Disposition'])}</td><td>{esc(x['Resolution'])}<br>{link('Evidence',x['Review source'])}</td></tr>''' for x in data['errors'])
    overlap = ''.join(f'''<tr><td>{esc(x['Study 1'])}</td><td>{esc(x['Study 2'])}</td><td>{esc(x['What overlaps'])}</td><td>{esc(x['How we know'])}</td></tr>''' for x in data['overlaps'])
    stats = Counter(r['Review status'] for r in rows)
    flagged = sum(r['Please check']=='Yes' for r in rows)
    theme = '''*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:1.5rem}body{margin:0;background:#fffaeb;color:#231a06;font:16px/1.5 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
a{color:#8a5300;text-underline-offset:.17em}a:hover{color:#663d00}button,input,select{font:inherit;color:inherit}button,select{cursor:pointer}header,main,footer{display:block}.top{background:#fffdf5;border-bottom:1px solid #efe2bf}.top nav{max-width:1180px;margin:auto;padding:.8rem 1.2rem;display:flex;align-items:center;flex-wrap:wrap;gap:1rem}.brand{font-weight:800;font-size:1.25rem;text-decoration:none;color:#231a06}.top nav a:not(.brand){font-size:.9rem}.hero{background:#ffc21a;padding:2.7rem 1.2rem 2.3rem}.inner{max-width:1180px;margin:auto}h1{font-size:clamp(2rem,4vw,3.4rem);line-height:1.1;margin:0 0 .7rem;letter-spacing:-.055em}h2{font-size:1.55rem;line-height:1.22;letter-spacing:-.025em;margin:0 0 1rem}h3{font-size:1.13rem;line-height:1.35;margin:.35rem 0}.hero p{max-width:850px;margin:.5rem 0 1.1rem}.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:.65rem;margin-top:1.3rem}.metric{background:#ffdf6b;border:1px solid #b97d00;border-radius:12px;padding:.85rem}.metric strong{display:block;font-size:1.8rem;line-height:1.1;letter-spacing:-.035em}.metric span{font-size:.85rem}.content{max-width:1180px;margin:auto;padding:1.5rem 1.2rem 3rem}section{margin:0 0 2rem}.panel,.study{background:white;border:1px solid #efe2bf;border-radius:14px;padding:1rem 1.2rem;box-shadow:0 3px 14px -10px #80500044}.panel p{margin:.55rem 0}.statusline{font-size:.9rem;color:#5d5033}.buttons{display:flex;gap:.65rem;flex-wrap:wrap;align-items:center}.button,button{display:inline-block;background:#fff2c2;border:1px solid #b99c53;border-radius:8px;padding:.5rem .8rem;font-weight:650;text-decoration:none}.button:hover,button:hover{background:#ffdf6b}.primary{background:#ffc21a;border-color:#b77b00;color:#2a1e00}.filters{display:grid;grid-template-columns:2fr repeat(3,minmax(0,1fr));gap:.8rem;margin:1rem 0;align-items:end}.filters label{display:grid;gap:.25rem;font-weight:650;font-size:.83rem;color:#554527}input,select{width:100%;min-width:0;border:1px solid #9b8756;border-radius:8px;background:white;padding:.55rem}.study{margin:0 0 .8rem}.study header{display:flex;align-items:start;gap:.8rem;justify-content:space-between}.accessions{font-size:.8rem;line-height:1.6;color:#5d5033;overflow-wrap:anywhere}.state{font-size:.73rem;line-height:1.3;font-weight:700;background:#f5f0e2;color:#5d5033;border:1px solid #e2d6ba;border-radius:8px;padding:.35rem .5rem;max-width:220px;flex-shrink:0}.state[data-status=Source-confirmed]{background:#e8f4eb;color:#215334;border-color:#bbd8c3}.state[data-status=Unresolved]{background:#ffece6;color:#873510;border-color:#f5c2aa}.state[data-status=Qualified]{background:#fff2c2;color:#624100;border-color:#e8d18e}.review{font-size:.93rem;margin:.6rem 0;color:#493a1c}.counts{display:flex;flex-wrap:wrap;gap:.6rem 1.5rem;font-size:.84rem;padding:.65rem 0;border-top:1px solid #efe2bf;border-bottom:1px solid #efe2bf}.counts strong{color:#231a06}.counts span{color:#5d5033}details{margin-top:.65rem}summary{cursor:pointer;font-weight:650;color:#8a5300;padding:.35rem 0}dl{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.7rem;margin:.5rem 0}dl div{background:#fffdf5;border:1px solid #efe2bf;border-radius:7px;padding:.55rem .65rem}dt{font-size:.76rem;font-weight:700;color:#5d5033}dd{margin:.2rem 0 0;overflow-wrap:anywhere;font-size:.9rem}.annotation p,.original li{font-size:.87rem}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:.86rem}th,td{text-align:left;padding:.65rem .55rem;border-bottom:1px solid #efe2bf;vertical-align:top}th{background:#fff2c2;white-space:nowrap}td{min-width:90px;overflow-wrap:anywhere}td:last-child{min-width:140px}.study[hidden]{display:none}footer{background:#fff2c2;text-align:center;padding:1rem;color:#5d5033;font-size:.86rem}:focus-visible{outline:3px solid #9a5b00;outline-offset:3px}@media(max-width:800px){.stats,.filters{grid-template-columns:repeat(2,minmax(0,1fr))}dl{grid-template-columns:repeat(2,minmax(0,1fr))}.study header{display:block}.state{display:inline-block;max-width:none;margin:.35rem 0}}@media(max-width:480px){.stats{gap:.4rem}.metric strong{font-size:1.45rem}.filters,dl{grid-template-columns:1fr}.panel,.study{padding:.85rem}.top nav{gap:.6rem}.hero{padding:2rem 1rem}}@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}}'''
    page = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="PancHub human study annotations, evidence, cohort overlap and source-supported correction proposals.">
<title>Human study curation · PancHub</title><meta name="theme-color" content="#ffc21a"><style>{theme}</style></head>
<body><div class="top"><nav aria-label="Page"><a class="brand" href="index.html">PancHub</a><a href="#studies">Studies</a><a href="#corrections">Catalog corrections</a><a href="#overlaps">Cohort overlap</a><a href="#method">Methods</a></nav></div>
<div class="hero"><div class="inner"><h1>Human study curation</h1><p>Patient-level study context for pancreatic single-cell, spatial and chromatin accessibility data — therapy history, specimen collection, preservation, pairing, shared cohorts and available annotation files.</p>
<div class="buttons"><a class="button primary" href="data/human_study_annotations.csv" download>Download study annotations (CSV)</a><a class="button" href="data/human_study_annotations.json" download>Download data with evidence (JSON)</a></div>
<div class="stats"><div class="metric"><strong>{len(rows)}</strong><span>Study rows</span></div><div class="metric"><strong>{data['unique_accessions']}</strong><span>GEO accessions, including parents</span></div><div class="metric"><strong>{data['unique_patient_labeled_records']:,}</strong><span>Distinct patient-labeled records in snapshot</span></div><div class="metric"><strong>{len(data['errors'])}</strong><span>Catalog discrepancy decisions</span></div></div></div></div>
<main class="content"><section id="method" class="panel"><h2>Reading the curation</h2><p><strong>Snapshot: {esc(data['as_of'])}.</strong> {esc(data['method'])}</p><p>{esc(data['limitations'])}</p><p class="statusline"><strong>Review status applies to the specific review note, not verification of every field:</strong> {stats['Source-confirmed']} source-confirmed · {stats['Qualified']} qualified · {stats['Unresolved']} unresolved · {stats['Imported; not independently verified']} retained workbook entries. All {flagged} rows originally flagged for review have a disposition.</p><p class="statusline">Not reported means the information was not established in the reviewed sources; it is not proof of absence. Not found for annotation files is not proof that no annotations exist. Patient-labeled record count is the original snapshot and includes some records identified as mislabeled below.</p></section>
<section id="studies"><h2>Study annotations</h2><div class="panel"><div class="filters">
<label>Search accession, title, therapy or evidence<input id="search" type="search" placeholder="e.g. GSE267209, FOLFIRINOX, frozen"></label>
<label>Therapy<select id="treatment">{options(r['Treatment before sampling'] for r in rows)}</select></label>
<label>Review status<select id="status">{options(r['Review status'] for r in rows)}</select></label>
<label>Preservation<select id="preservation">{options(r['Tissue preservation'] for r in rows)}</select></label>
<label>Cell-level annotation<select id="annotation">{options(r['Cell-level annotations'] for r in rows)}</select></label>
<label>Original review flag<select id="flag"><option value="">All</option><option value="Yes">Flagged</option><option value="No">Not flagged</option></select></label></div><div class="buttons"><button type="button" id="reset">Reset filters</button><span class="statusline" id="result-count" aria-live="polite">{len(rows)} study rows</span></div></div><div id="study-list" style="margin-top:1rem">{''.join(cards)}</div><p id="empty" hidden>No studies match these filters.</p></section>
<section id="corrections" class="panel"><h2>Catalog discrepancy decisions</h2><p>{len(data['errors'])} discrepancies reviewed. Confirmed corrections and supported proposals are separated from unresolved source conflicts. These decisions are not a silent override of the canonical sample table; a second reader and catalog rebuild are needed for sample-level changes.</p><div class="scroll"><table><thead><tr><th>Accession</th><th>Field</th><th>Disposition</th><th>Source-supported decision</th></tr></thead><tbody>{fixes}</tbody></table></div></section>
<section id="overlaps" class="panel"><h2>Shared and potentially overlapping cohorts</h2><p>Use these links to avoid double-counting individuals across atlases. Same article, group, or project is not sufficient to prove identical patients. The evidence strength is retained from the supplied workbook.</p><div class="scroll"><table><thead><tr><th>Study 1</th><th>Study 2</th><th>Overlap</th><th>Basis</th></tr></thead><tbody>{overlap}</tbody></table></div></section>
</main><footer>PancHub · Source-linked human study annotation snapshot · <a href="index.html">Return to dataset catalog</a></footer>
<script>
(() => {{
 const ids=['search','treatment','status','preservation','annotation','flag'];
 const controls=Object.fromEntries(ids.map(id=>[id,document.getElementById(id)]));
 const studies=Array.from(document.querySelectorAll('.study'));
 const haystack=new Map(studies.map(el=>[el,el.textContent.toLowerCase()]));
 const count=document.getElementById('result-count');
 function update() {{
  const q=controls.search.value.trim().toLowerCase();
  const token=q.match(/^gse\\d+$/i);
  let shown=0;
  for(const el of studies) {{
   const match=(!q||(token?el.dataset.accessions.toLowerCase().split(' ').includes(q):haystack.get(el).includes(q))) &&
      ids.slice(1).every(k=>!controls[k].value||el.dataset[k]===controls[k].value);
   el.hidden=!match;if(match)shown++;
  }}
  count.textContent=shown.toLocaleString()+' of '+studies.length+' study rows';
  document.getElementById('empty').hidden=shown!==0;
 }}
 for(const key of ids) controls[key].addEventListener(key==='search'?'input':'change',update);
 document.getElementById('reset').addEventListener('click',()=>{{ids.forEach(k=>controls[k].value='');history.replaceState(null,'',location.pathname+location.search);update();}});
 function fromHash(){{const match=location.hash.match(/^#(GSE\\d+)$/i);if(match){{controls.search.value=match[1];update();document.getElementById('studies').scrollIntoView();}}}}
 window.addEventListener('hashchange',fromHash);fromHash();
}})();
</script></body></html>'''
    DATASET_PAGE.write_text(page, encoding='utf-8')
    print(f'Built {len(rows)} study cards, {len(data["errors"])} correction rows, {len(data["overlaps"])} cohort overlap rows.')

if __name__ == '__main__':
    main()
