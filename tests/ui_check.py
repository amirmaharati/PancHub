"""Standard checks for the PDAC catalog page.

Usage: python ui_check.py <path to html> <output folder> [chrome path]
Writes results.json and screenshots to the output folder. Exit code 1 if a check fails.
Needs: pip install playwright ; Chrome or `playwright install chromium`.
Add new checks at the end of CHECKS; do not remove other agents' checks.
"""
import csv, json, os, re, statistics, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

html = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
chrome = sys.argv[3] if len(sys.argv) > 3 else next((p for p in ['/usr/bin/google-chrome', r'C:\Program Files\Google\Chrome\Application\chrome.exe'] if os.path.exists(p)), None)
URL = html.as_uri()
results, errors = [], []

def record(name, ok, detail='', known=False):
    results.append({'check': name, 'ok': bool(ok), 'known_issue': known, 'detail': str(detail)[:400]})

def count_in(page, sel='#result-count'):
    t = page.inner_text(sel) if page.query_selector(sel) else ''
    m = re.search(r'([\d,]+)', t)
    return (int(m.group(1).replace(',', '')) if m else None), t

def type_search(page, text):
    before = page.inner_text('#result-count')
    t0 = time.perf_counter()
    page.fill('#search', text)
    try:
        page.wait_for_function('b => document.querySelector("#result-count").innerText !== b', arg=before, timeout=5000)
    except Exception:
        pass
    return round((time.perf_counter() - t0) * 1000)

with sync_playwright() as p:
    kw = {'args': ['--no-sandbox']}
    if chrome: kw['executable_path'] = chrome
    b = p.chromium.launch(**kw)
    ctx = b.new_context(viewport={'width': 1440, 'height': 900}, accept_downloads=True)
    pg = ctx.new_page()
    pg.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: errors.append(str(e)))
    t0 = time.perf_counter(); pg.goto(URL); pg.wait_for_selector('#results >> *', timeout=15000)
    load_ms = round((time.perf_counter() - t0) * 1000)
    n_all, _ = count_in(pg)
    record('catalog loads with results', n_all and n_all > 0, f'{n_all} results, {load_ms} ms')
    pg.screenshot(path=str(out / 'catalog-1440.png'))

    # exact accession first
    ms = type_search(pg, 'GSE274673')
    first = pg.inner_text('#results > *:first-child') if pg.query_selector('#results > *') else ''
    record('exact accession GSE274673 is first result', 'GSE274673' in first, f'{ms} ms; first: {first[:80]!r}')
    search_ms = ms

    # zero matches
    type_search(pg, 'zzqqxxnotathing')
    n0, t = count_in(pg)
    record('no-match search shows 0', n0 == 0 or 'no ' in t.lower(), t)

    # combined filter + CSV equals on-screen count (type then download at once)
    pg.fill('#search', '')
    pg.fill('#search', 'Xenium')
    with pg.expect_download() as d:
        pg.click('#download')
    path = d.value.path()
    csv_rows = list(csv.reader(open(path, encoding='utf-8-sig')))[1:]
    rows = len(csv_rows)
    pg.wait_for_timeout(600)
    n_x, t = count_in(pg)
    # The catalog CSV has one row per source-supported record, so compare like with like:
    # distinct accessions in the CSV vs the accession count, and CSV rows vs the record count on screen.
    m_rec = re.search(r'([\d,]+)\s+records?', t)
    n_rec = int(m_rec.group(1).replace(',', '')) if m_rec else n_x
    n_acc = len({r[0] for r in csv_rows})
    record('CSV right after typing matches on-screen count', n_acc == n_x and rows == n_rec,
           f'csv {n_acc} accessions in {rows} rows vs screen {t!r}')

    # samples tab
    pg.fill('#search', '')
    pg.click('#samples-view'); pg.wait_for_timeout(1500)
    n_s, t = count_in(pg)
    record('samples tab loads', n_s and n_s > 1000, t)
    pg.screenshot(path=str(out / 'samples-1440.png'))
    ms_s = type_search(pg, 'GSM9294399')
    body = pg.inner_text('#results')
    record('sample in two series shows GSE310353 and GSE310352', 'GSE310353' in body and 'GSE310352' in body, f'{ms_s} ms; {body[:200]!r}')

    # curation notes
    pg.fill('#search', '')
    pg.click('#review-view'); pg.wait_for_timeout(500)
    n_r, t = count_in(pg)
    record('curation notes tab loads', n_r and n_r > 0, t)
    pg.click('#catalog-view'); pg.wait_for_timeout(300)

    # open a dataset detail
    link = pg.query_selector('#results button, #results [role=button], #results h3 a, #results h3 button')
    if link:
        link.click(); pg.wait_for_timeout(400)
        record('dataset detail opens', pg.evaluate('document.querySelector("#detail")?.open === true'), '')
        pg.screenshot(path=str(out / 'detail-1440.png'))
        pg.keyboard.press('Escape')

    # keyboard: first Tab lands on a focusable element with a visible outline
    pg.keyboard.press('Tab')
    focus = pg.evaluate('(() => { const e=document.activeElement; const s=getComputedStyle(e); return e.tagName + " " + s.outlineStyle + " " + s.outlineWidth })()')
    record('keyboard focus is visible', 'none' not in focus, focus)

    # widths
    for w in (768, 390, 320):
        p2 = ctx.new_page(); p2.set_viewport_size({'width': w, 'height': 844})
        p2.goto(URL); p2.wait_for_selector('#results >> *', timeout=15000)
        sw = p2.evaluate('document.documentElement.scrollWidth')
        record(f'no sideways scroll at {w}px', sw <= w, f'scrollWidth {sw}')
        p2.screenshot(path=str(out / f'catalog-{w}.png'))
        p2.close()

    record('no console errors', not errors, errors[:5])

    # ---- Role 4 (search and UX) checks, added 2026-12-03 ----
    def fresh(url=URL):
        q = ctx.new_page()
        q.on('console', lambda m: errors.append(m.text) if m.type == 'error' else None)
        q.on('pageerror', lambda e: errors.append(str(e)))
        q.goto(url); q.wait_for_selector('#results >> *', timeout=15000)
        return q

    def samples_ready(q):
        q.wait_for_function('/\\d/.test(document.querySelector("#sample-count").textContent)', timeout=20000)

    def settle(q, ms=400):
        q.wait_for_timeout(ms)

    def first_text(q):
        el = q.query_selector('#results > *:first-child')
        return el.inner_text() if el else ''

    def first_ids(q, n=3):
        return q.eval_on_selector_all('#results .entry .accession', f'els => els.slice(0, {n}).map(e => e.textContent)')

    def download_rows(q):
        with q.expect_download() as d:
            q.click('#download')
        return list(csv.reader(open(d.value.path(), encoding='utf-8-sig')))

    r4 = fresh()
    samples_ready(r4)

    # CSV must never export the previous filter (start from the full list, type, download at once)
    settle(r4)
    r4.fill('#search', 'Xenium')
    got = download_rows(r4)
    settle(r4, 500)
    n_x, t = count_in(r4)
    acc = {row[0] for row in got[1:]}
    record('CSV right after typing does not export the previous filter', len(acc) == n_x,
           f'csv {len(acc)} accessions vs screen {t!r}')

    # Samples: every series of a multi-series sample is shown, catalog entry first; CSV keeps original list
    r4.fill('#search', ''); settle(r4)
    r4.click('#samples-view'); settle(r4)
    r4.fill('#search', 'GSM9294399'); settle(r4)
    row = r4.inner_text('#results tbody tr') if r4.query_selector('#results tbody tr') else ''
    i3, i2 = row.find('GSE310353'), row.find('GSE310352')
    record('multi-series sample lists catalog series first', 0 <= i3 < i2, repr(row[:160]))
    got = download_rows(r4)
    col = got[0].index(next(h for h in got[0] if h.lower().startswith('series'))) if got else -1
    val = got[1][col] if len(got) > 1 and col >= 0 else ''
    record('sample CSV keeps the original series list', set(val.split(';')) == {'GSE310352', 'GSE310353'}, repr(val))

    # Exact IDs rank first in the Catalog tab (also when sorted by accession or title)
    r4.click('#catalog-view'); settle(r4)
    exact = ['GSE277782', 'E-MTAB-15702', 'HRA010432', 'Zenodo 16732564', 'SCP1644', 'EGAD00001006448',
             'phs004079.v1.p1', 'STT0000061', 'kx6b69n3cb.1', 'OMIX002487']
    bad = []
    for sort in ('curated', 'accession', 'title'):
        r4.select_option('#sort', sort)
        for acc_id in exact:
            r4.fill('#search', acc_id); settle(r4, 300)
            ids = first_ids(r4, 1)
            if not ids or ids[0] != acc_id: bad.append(f'{sort}:{acc_id}->{ids[:1]}')
    r4.select_option('#sort', 'curated')
    record('exact accession ranks first in Catalog (all sorts)', not bad, bad[:6])

    paper = {'28757253': ['GSE99275'], 'PMID 28757253': ['GSE99275'], 'PMID:22955616': ['GSE341062', 'GSE340918'],  # 23 ENCODE series cite this paper since the 6 Dec search; first two in catalog order
             '10.1002/ctm2.70810': ['GSE337859'], 'https://doi.org/10.1002/ctm2.70810': ['GSE337859'],
             'doi:10.1002/ctm2.70810': ['GSE337859'], 'GSM9294399': ['GSE310353']}
    bad = []
    for qtext, want in paper.items():
        r4.fill('#search', qtext); settle(r4, 300)
        ids = first_ids(r4, len(want))
        if sorted(ids) != sorted(want): bad.append(f'{qtext}->{ids}')
    record('PMID, DOI and GSM search puts the linked entry first', not bad, bad)

    # Exact sample ID first in the Samples tab, whatever the sort
    r4.click('#samples-view'); settle(r4)
    bad = []
    for sort in ('curated', 'accession', 'title'):
        r4.select_option('#sort', sort)
        r4.fill('#search', 'GSM9294399'); settle(r4, 300)
        first = r4.inner_text('#results tbody tr') if r4.query_selector('#results tbody tr') else ''
        if not first.startswith('GSM9294399'): bad.append(f'{sort}: {first[:40]!r}')
    r4.select_option('#sort', 'curated')
    record('exact sample ID ranks first in Samples', not bad, bad)

    # Synonyms: both spellings give the same result set, in both tabs
    pairs = [('PDAC', 'pancreatic ductal adenocarcinoma'), ('scRNA-seq', 'single-cell RNA'),
             ('snRNA-seq', 'single-nucleus RNA'), ('ATAC', 'chromatin accessibility'), ('mouse', 'murine'),
             ('organoid', 'PDO'), ('xenograft', 'PDX')]
    for tab in ('catalog', 'samples'):
        r4.click(f'#{tab}-view'); settle(r4)
        bad = []
        for a, b2 in pairs:
            r4.fill('#search', a); settle(r4, 300); na, _ = count_in(r4)
            r4.fill('#search', b2); settle(r4, 300); nb, _ = count_in(r4)
            if not na or na != nb: bad.append(f'{a}={na} vs {b2}={nb}')
        r4.fill('#search', 'Visium'); settle(r4, 300); nv, _ = count_in(r4)
        r4.fill('#search', 'spatial'); settle(r4, 300); nsp, _ = count_in(r4)
        if not nv or nsp < nv: bad.append(f'spatial={nsp} < Visium={nv}')
        record(f'synonym search gives the same results ({tab})', not bad, bad)
    r4.fill('#search', ''); r4.click('#catalog-view'); settle(r4)

    # No results: clear message with a working "clear" button (Catalog and Samples)
    for tab in ('catalog', 'samples'):
        r4.click(f'#{tab}-view'); settle(r4)
        n_tab, _ = count_in(r4)
        r4.fill('#search', 'zzqqxxnotathing'); settle(r4)
        msg = r4.inner_text('#results')
        btn = r4.query_selector('#results button.clear-filters')
        ok = bool(btn) and 'zzqqxxnotathing' in msg
        if btn:
            btn.click(); settle(r4)
        n_after, _ = count_in(r4)
        record(f'no-results message offers clear filters ({tab})', ok and n_after == n_tab and r4.input_value('#search') == '',
               f'{msg[:120]!r}; after clear {n_after} vs {n_tab}')
    r4.click('#catalog-view'); settle(r4)

    # Keyboard: "/" focuses search, Esc clears it
    r4.evaluate('document.activeElement && document.activeElement.blur()')
    r4.keyboard.press('/')
    focused = r4.evaluate('document.activeElement.id')
    record('"/" focuses search', focused == 'search' and r4.input_value('#search') == '', f'active {focused!r}, value {r4.input_value("#search")!r}')
    r4.keyboard.type('xenium'); settle(r4)
    r4.keyboard.press('Escape')
    n_esc, _ = count_in(r4)
    record('Esc clears search at once', r4.input_value('#search') == '' and n_esc == n_all, f'{n_esc} vs {n_all}')

    # URL hash keeps search, filters, sort and tab (reload and shared link, file://)
    r4.fill('#search', 'xenium'); r4.select_option('#species', 'Human'); r4.select_option('#sort', 'accession'); settle(r4)
    n_h, _ = count_in(r4)
    url_h = r4.url
    r4.reload(); r4.wait_for_selector('#results >> *'); samples_ready(r4); settle(r4)
    n_r, _ = count_in(r4)
    ok = (r4.input_value('#search') == 'xenium' and r4.input_value('#species') == 'Human'
          and r4.input_value('#sort') == 'accession' and n_r == n_h)
    record('reload keeps search, filters and sort (Catalog)', ok and '#' in url_h, f'{url_h.split("#")[-1]!r}: {n_r} vs {n_h}')
    r4.click('#samples-view'); settle(r4)
    r4.fill('#search', 'visium'); r4.select_option('#s-species', 'Human'); settle(r4)
    n_h, _ = count_in(r4)
    url_s = r4.url
    shared = fresh(url_s); samples_ready(shared); settle(shared)
    n_r, _ = count_in(shared)
    ok = (shared.get_attribute('#samples-view', 'aria-pressed') == 'true' and shared.input_value('#search') == 'visium'
          and shared.input_value('#s-species') == 'Human' and n_r == n_h)
    record('shared link opens the same Samples view', ok and url_s.startswith('file:'), f'{url_s.split("#")[-1]!r}: {n_r} vs {n_h}')
    shared.close()
    # Editing the hash in an open page (back button, pasted link) updates the results
    r4.evaluate("location.hash = 'q=GSE274673'"); settle(r4)
    ids = first_ids(r4, 1)
    record('changing the URL hash updates the page', r4.input_value('#search') == 'GSE274673' and ids == ['GSE274673']
           and r4.get_attribute('#catalog-view', 'aria-pressed') == 'true', f'{r4.input_value("#search")!r} {ids}')

    # "View N GEO sample records matching this search": both tabs use the same filters, so the number matches
    r4.click('#samples-view'); settle(r4)
    r4.fill('#search', ''); r4.select_option('#s-species', 'Mouse'); settle(r4)
    r4.click('#catalog-view'); settle(r4)
    r4.fill('#search', 'visium'); settle(r4)
    jump = r4.query_selector('#result-extra button')
    jt = jump.inner_text() if jump else ''
    m_j = re.search(r'([\d,]+)', jt)
    n_j = int(m_j.group(1).replace(',', '')) if m_j else None
    if jump: jump.click(); settle(r4)
    n_d, td = count_in(r4)
    record('sample jump count matches the Samples tab', n_j is not None and n_j == n_d, f'{jt!r} vs {td!r}')
    r4.fill('#search', 'zzqqxxnotathing'); settle(r4)
    msg = r4.inner_text('#results')
    record('no-results message names the active filters', 'Species: Mouse' in msg, repr(msg[:160]))
    r4.click('#clear-all'); settle(r4)
    left = r4.url.split('#', 1)[1] if '#' in r4.url else ''
    record('Clear all removes search and filters from the URL hash',
           not re.search(r'(^|&)(q|species|s-[a-z_]+)=', left), r4.url[-80:])
    r4.close()

    # ---- PancHub quick wins (type cards, card facts, year and yes/no filters), added 2026-12-11 ----
    if pg.query_selector('#categories'):
        q5 = fresh(); samples_ready(q5); settle(q5)
        n_all, _ = count_in(q5)
        # Each type card's count equals the result count after clicking it
        bad = []
        for card in q5.query_selector_all('.cat-card'):
            shown = int(card.query_selector('.cat-count').inner_text().replace(',', ''))
            card.click(); settle(q5, 300)
            got, _ = count_in(q5)
            if got != shown or card.get_attribute('aria-pressed') != 'true':
                bad.append((card.query_selector('.cat-title').inner_text(), shown, got))
        record('type card counts match the results they show', not bad, bad)
        q5.click('#clear-all'); settle(q5)
        # Every card shows Year, GEO records, Files and Access
        labels = q5.eval_on_selector_all('#results .entry:nth-child(-n+20)', 'els => els.map(e => [...e.querySelectorAll(".facts dt")].map(d => d.textContent).join(","))')
        record('dataset cards show Year, GEO records, Files, Access', labels and all(l == 'Year,GEO records,Files,Access' for l in labels), labels[:2])
        # Year range: only datasets made public in the range, newest first; kept in the address
        q5.click('.quick-year[data-span="5"]'); q5.select_option('#sort', 'newest'); settle(q5)
        n5, _ = count_in(q5)
        yrs = q5.eval_on_selector_all('#results .entry', 'els => els.map(e => +e.querySelector(".facts dd").textContent || 0)')
        lo = int(q5.input_value('#year-from'))
        record('year filter keeps only that range, newest first',
               0 < n5 < n_all and all(y >= lo for y in yrs) and yrs == sorted(yrs, reverse=True), f'{n5} of {n_all}, from {lo}')
        # Yes/No filter narrows the list, combines with the year, and survives a reload
        q5.check('#flag-raw'); settle(q5)
        n_raw, _ = count_in(q5)
        q5.reload(); q5.wait_for_selector('#results >> *'); samples_ready(q5); settle(q5)
        n_back, _ = count_in(q5)
        record('yes/no filter narrows results and survives reload',
               0 < n_raw <= n5 and n_back == n_raw and q5.is_checked('#flag-raw') and q5.input_value('#year-from') == str(lo),
               f'{n_raw} then {n_back}; {q5.url.split("#")[-1]}')
        q5.click('#clear-all'); settle(q5)
        left = q5.url.split('#', 1)[1] if '#' in q5.url else ''
        record('Clear all also clears year and yes/no filters', not re.search(r'(^|&)(has|yf|yt)=', left), left)
        q5.close()

    # ---- GitHub issue links (missing dataset, wrong label), added 2026-12-11 ----
    if pg.query_selector('#contribute'):
        q6 = fresh()
        hrefs = [q6.get_attribute(s, 'href') or '' for s in ('#submit-dataset', '#report-label')]
        q6.click('#results .entry h3 button'); q6.wait_for_selector('dialog[open] .report-link')
        acc = q6.inner_text('#detail-kicker').split('·')[-1].strip()
        report = q6.get_attribute('dialog[open] .report-link', 'href') or ''
        q6.keyboard.press('Escape')
        type_search(q6, 'zzqqxxnotathing')
        submit = q6.get_attribute('.empty-submit a', 'href') or ''
        record('report and submit links open the GitHub issue forms, filled in',
               'template=missing-dataset.yml' in hrefs[0] and 'template=wrong-label.yml' in hrefs[1]
               and 'template=wrong-label.yml' in report and 'accession=' + acc in report
               and 'template=missing-dataset.yml' in submit and 'accession=zzqqxxnotathing' in submit,
               [hrefs, report[-80:], submit[-80:]])
        q6.close()

    # ---- View tabs count the current search; curator notes hidden; no "Added by" filter, added 2026-12-11 ----
    if pg.query_selector('.results-toolbar .view-switch'):
        q7 = fresh()
        q7.wait_for_function('document.querySelector("#sample-count").innerText !== "…"', timeout=20000)
        tab = lambda: [int(q7.inner_text(s).replace(',', '') or -1) for s in ('#catalog-count', '#sample-count', '#review-count')]
        totals = tab()
        type_search(q7, 'GSE235315'); settle(q7)
        found = tab()
        cards = len(q7.query_selector_all('#results .entry'))
        jump, _ = count_in(q7, '#result-extra')
        q7.click('#review-view'); settle(q7)
        notes = len(q7.query_selector_all('#results .entry'))
        q7.click('#samples-view'); settle(q7)
        samples_n, _ = count_in(q7)
        record('view tabs count the matches for the current search',
               found[0] == cards and found[1] == samples_n == (jump or samples_n) and found[2] == notes
               and found[0] < totals[0] and found[1] < totals[1],
               f'totals {totals}, search {found}, cards {cards}, samples {samples_n}, notes {notes}')
        q7.click('#catalog-view'); q7.fill('#search', ''); settle(q7)
        record('view tabs show the totals again when the search is cleared', tab() == totals, f'{tab()} vs {totals}')
        hidden = q7.evaluate("""() => { const p = document.querySelector('#result-count'), r = p.getBoundingClientRect();
          return r.width <= 1 && r.height <= 1 && p.innerText.length > 0; }""")
        inside = q7.evaluate("() => !!document.querySelector('.catalog-layout > .results-toolbar .view-switch')")
        record('count line is read aloud but not shown; tabs sit with the results', hidden and inside, [hidden, inside])
        record('no "Added by" filter, chip or CSV column',
               not q7.query_selector('#origin') and 'Added by' not in q7.inner_text('#catalog')
               and 'Auto-imported' not in q7.inner_text('#results'), '')
        leaks = []
        for query in ('qnk98sfr2', 'GSE263364', 'GSE345774', 'GSE202051'):
            type_search(q7, query); settle(q7)
            q7.click('#results .entry h3 button'); q7.wait_for_selector('dialog[open]')
            text = q7.inner_text('#detail-content')
            if q7.query_selector('dialog[open] td .accession'):
                q7.click('dialog[open] td .accession'); q7.wait_for_selector('dialog[open] h3')
                text += q7.inner_text('#detail-content')
            q7.keyboard.press('Escape')
            leaks += [query + ': ' + w for w in re.findall(r'Claude|ChatGPT|Amir|[Ff]ound by|Screening note|dataset search|Added by the search|page check|needs_you|Read automatically from GEO', text)]
        record('dataset and sample windows show no curator notes', not leaks, leaks[:6])
        q7.close()

    # ---- Simpler search: one Treatment filter, Technology follows Assay, no Check status or library strategy filter, added 2026-12-11 ----
    if pg.query_selector('#treatment'):
        q8 = fresh(); samples_ready(q8); settle(q8, 800)
        gone = [i for i in ('#therapy', '#experiment', '#check', '#s-ptx', '#s-exp', '#s-check', '#s-library_strategy') if q8.query_selector(i)]
        record('no Check status, separate therapy/experiment or library strategy filters', not gone, gone)
        opts = lambda sel: q8.eval_on_selector_all(sel + ' option', 'os => os.map(o => o.value).filter(Boolean)')
        t_all = opts('#platform')
        q8.select_option('#modality', 'Spatial transcriptomics'); settle(q8)
        t_sp = opts('#platform')
        record('catalog Technology lists only spatial technologies after Assay = Spatial',
               0 < len(t_sp) < len(t_all) and '10x Chromium' not in t_sp and 'Visium' in t_sp, [len(t_all), t_sp[:8]])
        q8.select_option('#modality', ''); settle(q8)
        record('catalog Technology list comes back when Assay is cleared', len(opts('#platform')) == len(t_all))
        q8.select_option('#treatment', 'Patient: treatment-naive'); settle(q8)
        n_tn, _ = count_in(q8)
        record('catalog Treatment filter narrows the results', n_tn and n_tn > 0, n_tn)
        q8.click('#clear-all'); settle(q8)
        q8.click('#samples-view'); settle(q8)
        a_all = opts('#s-assay')
        record('sample Assay list has no bulk RNA-seq', not any('Bulk' in a for a in a_all), a_all)
        s_all = opts('#s-platform')
        q8.select_option('#s-assay', 'Spatial transcriptomics'); settle(q8)
        s_sp = opts('#s-platform')
        record('sample Technology lists only spatial technologies after Assay = Spatial',
               0 < len(s_sp) < len(s_all) and '10x Chromium' not in s_sp, [len(s_all), s_sp[:8]])
        q8.select_option('#s-treatment', 'Lab model: treated'); settle(q8)
        n_lab, _ = count_in(q8)
        record('sample Treatment filter works together with Assay', n_lab is not None and n_lab > 0, n_lab)
        q8.close()

    # ---- Custom dropdowns: groups, live counts, several values, keyboard, phone sheet (Agent 1), added 2026-12-11 ----
    if pg.query_selector('.dd-trigger'):
        q9 = fresh(); samples_ready(q9); settle(q9, 600)
        bad = q9.eval_on_selector_all('#filters select, #sort',
          "ss => ss.filter(s => !s.closest('.dd') || s.tabIndex !== -1 || !document.getElementById(s.id + '-button')).map(s => s.id)")
        record('every filter and the sort are drawn as custom dropdowns; the native select is hidden from Tab', not bad, bad)
        q9.locator('#catalog').scroll_into_view_if_needed()
        q9.focus('#treatment-button'); q9.keyboard.press('ArrowDown'); settle(q9, 500)
        heads = q9.eval_on_selector_all('.dd-panel .dd-group-head', 'hs => hs.map(h => h.textContent)')
        labels = q9.eval_on_selector_all('.dd-panel .dd-label', 'ls => ls.map(l => l.textContent)')
        record('Treatment list is grouped (Patient, Lab model) without repeating the prefix',
               'Patient' in heads and 'Lab model' in heads and not any(l.startswith(('Patient:', 'Lab model:')) for l in labels), [heads, labels[:6]])
        shown = q9.evaluate('''() => { const o = [...document.querySelectorAll('.dd-panel .dd-opt')].find(o => o.textContent.startsWith('Treatment-naive'));
          return o ? +o.querySelector('.dd-count').textContent.replace(/,/g, '') : null; }''')
        q9.keyboard.press('ArrowDown'); q9.keyboard.press('Space'); settle(q9)
        n_a, _ = count_in(q9)
        record('count next to a value equals the results after picking it', shown is not None and shown == n_a, [shown, n_a])
        q9.keyboard.press('ArrowDown'); q9.keyboard.press('ArrowDown'); q9.keyboard.press('ArrowDown'); q9.keyboard.press('Space'); settle(q9)
        picked = q9.eval_on_selector('#treatment', 's => [...s.selectedOptions].map(o => o.value)')
        n_ab, _ = count_in(q9)
        q9.keyboard.press('Escape'); settle(q9, 300)
        record('Esc closes the list and returns focus to the field', q9.evaluate('document.activeElement.id') == 'treatment-button'
               and not q9.query_selector('.dd-panel:not(.dd-closing)'), q9.evaluate('document.activeElement.id'))
        q9.select_option('#treatment', picked[1]); settle(q9)
        n_b, _ = count_in(q9)
        q9.select_option('#treatment', picked); settle(q9)
        record('two values in one filter match either (keyboard: arrows and Space)', len(picked) == 2 and max(n_a, n_b) <= n_ab <= n_a + n_b,
               [picked, n_a, n_b, n_ab])
        q9.reload(); q9.wait_for_selector('#results >> *'); samples_ready(q9); settle(q9)
        again = q9.eval_on_selector('#treatment', 's => [...s.selectedOptions].map(o => o.value)')
        n_r, _ = count_in(q9)
        record('reload keeps both values of a filter', sorted(again) == sorted(picked) and n_r == n_ab
               and q9.inner_text('#treatment-button .dd-badge') == '2', [again, n_r, n_ab])
        q9.click('#treatment ~ .dd-clear'); settle(q9)
        record('the clear button on a field empties that filter', not q9.eval_on_selector('#treatment', 's => s.selectedOptions.length'))
        q9.click('#platform-button'); settle(q9, 400); q9.keyboard.type('visium'); settle(q9, 200)
        vis = q9.eval_on_selector_all('.dd-panel .dd-opt:not([hidden]) .dd-label', 'ls => ls.map(l => l.textContent)')
        q9.keyboard.press('Escape')
        record('long lists can be filtered by typing', vis and all('visium' in v.lower() for v in vis[1:]), vis)
        q9.click('#sort-button'); settle(q9, 400); q9.keyboard.press('End'); q9.keyboard.press('Enter'); settle(q9)
        record('sort dropdown works with the keyboard', q9.input_value('#sort') == 'title' and not q9.query_selector('.dd-panel:not(.dd-closing)'),
               q9.input_value('#sort'))
        q9.close()
        ph = b.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True).new_page()
        ph.on('pageerror', lambda e: errors.append(str(e)))
        ph.goto(URL); ph.wait_for_selector('#results >> *'); ph.locator('#species-button').scroll_into_view_if_needed()
        ph.tap('#species-button'); settle(ph, 500)
        sheet = ph.evaluate("(() => { const p = document.querySelector('.dd-panel.dd-sheet'); if (!p) return null; const r = p.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right), Math.round(r.bottom)]; })()")
        ph.screenshot(path=str(out / 'dropdown-sheet-390.png'))
        record('on phones the list opens as a sheet from the bottom', sheet == [0, 390, 844], sheet)
        ph.tap('.dd-shade', position={'x': 20, 'y': 20}); settle(ph, 400)
        record('tapping outside the sheet closes it', not ph.query_selector('.dd-panel:not(.dd-closing)'))
        ph.context.close()

    # ---- First version, plain-language questions, results per page, added 2026-12-11 ----
    if pg.query_selector('#ask-input'):
        q9 = fresh(); samples_ready(q9); settle(q9, 600)
        release = q9.inner_text('#release')
        record('first version: no "new" badge or count, month-only date',
               not q9.query_selector('.badge-new') and 'new in' not in release.lower()
               and 'January 2027' in release and not re.search(r'\d+ January', release), release)
        def ask(text):
            q9.fill('#ask-input', text); q9.click('#ask button[type=submit]'); settle(q9, 500)
            return q9.inner_text('#ask-result')
        said = ask('Which human Xenium datasets include treated patients?')
        n_q, _ = count_in(q9)
        record('question sets Species, Technology and Treatment filters',
               q9.input_value('#species') == 'Human' and q9.input_value('#platform') == 'Xenium'
               and q9.input_value('#treatment') == 'Patient: treated before sampling' and n_q and n_q > 0
               and 'datasets match' in said.replace('dataset matches', 'datasets match'), [n_q, said[:160]])
        ask('Mouse organoid scRNA-seq datasets since 2022')
        record('question sets model, assay and year',
               q9.input_value('#species') == 'Mouse' and q9.input_value('#model') == 'Organoid'
               and q9.input_value('#modality') == 'scRNA-seq' and q9.input_value('#year-from') == '2022', q9.url.split('#')[-1])
        ask('Human snRNA-seq samples from treatment-naive patients')
        record('a question about samples opens Samples with sample filters',
               q9.get_attribute('#samples-view', 'aria-pressed') == 'true' and q9.input_value('#s-assay') == 'snRNA-seq'
               and q9.input_value('#s-treatment') == 'Patient: treatment-naive', q9.url.split('#')[-1])
        q9.click('#ask-result button'); settle(q9, 500)
        record('undo after a question restores the earlier filters',
               q9.get_attribute('#samples-view', 'aria-pressed') == 'false' and q9.input_value('#model') == 'Organoid', q9.url.split('#')[-1])
        q9.click('#clear-all'); settle(q9)
        q9.click('#catalog-view'); settle(q9)
        n_total, _ = count_in(q9)
        for size in ('10', '30'):
            q9.select_option('#per-page', size); settle(q9)
            cards = len(q9.query_selector_all('#results .entry'))
            record(f'catalog shows {size} datasets per page', cards == min(int(size), n_total), [cards, q9.inner_text('.page-range')])
        q9.click('#pager button:has-text("Next")'); settle(q9)
        first = q9.inner_text('#results .entry .accession')
        q9.reload(); q9.wait_for_selector('#results >> *'); settle(q9, 500)
        record('page and page size survive a reload', q9.input_value('#per-page') == '30'
               and 'Page 2 of' in q9.inner_text('.page-range') and q9.inner_text('#results .entry .accession') == first,
               q9.url.split('#')[-1])
        samples_ready(q9); q9.click('#samples-view'); settle(q9, 600)
        rows = len(q9.query_selector_all('.sample-table tbody tr'))
        record('Samples table follows the page size', rows == 30, [rows, q9.inner_text('.page-range')])
        q9.close()

    # ---- Same answer in both views, record units (Role 4), added 2026-12-16 ----
    if pg.query_selector('#samples-view'):
        qa = fresh(); samples_ready(qa); settle(qa, 1200)
        val = lambda s: qa.eval_on_selector(s, 'x => [...x.selectedOptions].map(o => o.value).filter(Boolean)')
        shared = {'species': ('Human', 'species'), 'modality': ('Spatial transcriptomics', 'assay'),
                  'tissue': ('Primary PDAC', 'tissue'), 'treatment': ('Patient: treated before sampling', 'treatment')}
        for key, (value, _) in shared.items(): qa.select_option('#' + key, value); settle(qa, 150)
        qa.fill('#search', 'FOLFIRINOX'); settle(qa)
        n_ds, _ = count_in(qa)
        with_rec = qa.evaluate("() => [...document.querySelectorAll('#results .entry')].map(e => [e.querySelector('.accession').textContent, e.querySelectorAll('.facts dd')[1].textContent])")
        n_btn, _ = count_in(qa, '#result-extra')
        qa.screenshot(path=str(out / 'same-search-catalog.png'))
        qa.click('#samples-view'); settle(qa)
        n_sm, _ = count_in(qa)
        line = qa.inner_text('#result-extra')
        m_l = re.search(r'([\d,]+) GEO sample records? from ([\d,]+) datasets?', line)
        kept = {key: val('#s-' + other) for key, (_, other) in shared.items()}
        qa.screenshot(path=str(out / 'same-search-samples.png'))
        record('filters move from Catalog to Samples', all(kept[k] == [v] for k, (v, _) in shared.items()), kept)
        # Added 2027-01-01 after the review by Dr. Moaven: curated regimens, in two groups.
        split = qa.inner_text('.regimen-split') if qa.query_selector('.regimen-split') else ''
        record('FOLFIRINOX spatial search: confirmed and study-level regimens are counted apart',
               '155 sample records confirmed for the patient or sample' in split and '316 sample records reported for the study only' in split, split)
        record('FOLFIRINOX spatial search: both views give the same datasets and records',
               m_l and int(m_l.group(2)) == n_ds == 10 and 'in 8 study groups' in line and n_btn == n_sm == 471, [n_ds, n_btn, n_sm, line[:120], with_rec])
        record('cards show how many records match', dict(with_rec).get('GSE274557') == '6 of 57 match', with_rec)
        qa.select_option('#s-species', 'Mouse'); settle(qa); qa.click('#catalog-view'); settle(qa)
        record('filters move from Samples to Catalog', val('#species') == ['Mouse'], val('#species'))
        record('a shared filter is in the address once', '&s-' not in qa.url and 'species=Mouse' in qa.url, qa.url.split('#')[-1])
        qa.click('#clear-all'); settle(qa)
        # Any single shared filter value: the datasets of the Samples view are all in the Catalog view
        bad = []
        for key, other, values in (('tissue', 'tissue', ['Primary PDAC', 'Liver metastasis', 'Metastatic PDAC', 'PanIN / precursor lesion', 'Non-malignant tissue']),
                                   ('treatment', 'treatment', ['Patient: treatment-naive', 'Patient: treated before sampling', 'Lab model: treated']),
                                   ('modality', 'assay', ['TCR / BCR sequencing', 'snATAC-seq']), ('model', 'model', ['Organoid', 'Patient specimen'])):
            for value in values:
                qa.select_option('#' + key, value); settle(qa, 250)
                a_n, _ = count_in(qa); a_b, _ = count_in(qa, '#result-extra')
                qa.click('#samples-view'); settle(qa, 250)
                s_n, _ = count_in(qa)
                got = re.search(r'from ([\d,]+) datasets?', qa.inner_text('#result-extra'))
                s_d = int(got.group(1).replace(',', '')) if got else -1
                if a_b != s_n or not 0 < s_d <= a_n or val('#s-' + other) != [value]: bad.append([value, a_n, a_b, s_n, s_d])
                qa.click('#clear-all'); settle(qa, 200); qa.click('#catalog-view'); settle(qa, 200)
        record('every dataset found by its samples is also in the Catalog view', not bad, bad)
        # What one record is
        type_search(qa, 'GSE199102'); settle(qa)
        card = qa.inner_text('#results .entry')
        record('GSE199102 card says what its 608 records are', '608' in card and '601 tissue regions' in card and '7 empty control wells' in card, card[-200:])
        qa.screenshot(path=str(out / 'record-unit-card.png'))
        qa.click('#clear-all'); settle(qa)
        qa.fill('#ask-input', 'human primary PDAC spatial transcriptomics datasets following neoadjuvant FOLFIRINOX')
        qa.click('#ask button[type=submit]'); settle(qa, 600)
        n_ask, _ = count_in(qa)
        record('a question in plain words gives the same 10 datasets', n_ask == 10, [n_ask, qa.inner_text('#ask-result')[:200]])
        qa.close()

    # Linked raw deposit: reuse the existing GEO sample rows instead of counting them twice.
    linked = fresh()
    samples_ready(linked)
    total_before = linked.inner_text('#sample-count')
    type_search(linked, 'PRJNA1464488'); settle(linked)
    first = linked.locator('#results .entry').first
    record('raw BioProject is the first accession and shows four records',
           'PRJNA1464488' in first.inner_text() and bool(re.search(r'GEO records\s+4', first.inner_text(), re.I)), first.inner_text()[:250])
    first.locator('h3 button').click()
    linked.wait_for_selector('dialog[open]')
    detail = linked.inner_text('#detail-content')
    mapped = ['GSM9435666', 'GSM9435667', 'GSM9435668', 'GSM9435669']
    runs = ['SRR38495097', 'SRR38495096', 'SRR38495095', 'SRR38495094']
    record('BioProject detail displays four canonical GSMs and all raw runs',
           all(x in detail for x in mapped + runs) and '4 linked GEO sample records' in detail and
           'Whole deposit' not in detail and 'Sample-level records are stored for GEO series only.' not in detail, detail[-400:])
    linked.screenshot(path=str(out / 'linked-bioproject-detail.png'))
    linked.keyboard.press('Escape')
    linked.click('#samples-view'); settle(linked)
    n_linked, _ = count_in(linked)
    export = download_rows(linked)
    record('raw BioProject search and sample CSV use only four existing GEO records',
           n_linked == 4 and len(export) == 5 and all(x in str(export) for x in mapped + runs), [n_linked, len(export) - 1])
    type_search(linked, 'SRR38495094'); settle(linked)
    n_run, _ = count_in(linked)
    record('SRA run search resolves to its exact GEO record',
           n_run == 1 and 'GSM9435669' in linked.inner_text('#results'), n_run)
    linked.click('#clear-all'); settle(linked)
    record('global sample count does not increase for an alias',
           linked.inner_text('#sample-count') == total_before, total_before)
    linked.close()

    # ---- Timings (not pass/fail; written to results.json and printed) ----
    KEY_JS = '''async q => { const s = document.querySelector('#search'), r = document.querySelector('#results');
      return await new Promise(res => { let done = false; const t0 = performance.now();
        const mo = new MutationObserver(() => { if (done) return; done = true; mo.disconnect();
          requestAnimationFrame(() => res(performance.now() - t0)); });
        mo.observe(r, { childList: true, subtree: true });
        s.value = q; s.dispatchEvent(new Event('input', { bubbles: true }));
        setTimeout(() => { if (!done) { done = true; mo.disconnect(); res(-1); } }, 5000); }); }'''
    timings = {}
    INIT_JS = '''(() => { window.__t = {}; document.addEventListener('DOMContentLoaded', () => {
      __t.dcl = performance.now(); const sc = document.getElementById('sample-count');
      new MutationObserver((m, o) => { if (/\\d/.test(sc.textContent)) { __t.samples = performance.now(); o.disconnect(); } })
        .observe(sc, { childList: true, characterData: true, subtree: true }); }); })()'''
    loads, unpacks, indexes = [], [], []
    for _ in range(5):
        tp = ctx.new_page(); tp.add_init_script(INIT_JS)
        tp.goto(URL); samples_ready(tp); settle(tp, 1500)
        t_ = tp.evaluate('window.__t')
        loads.append(t_['dcl']); unpacks.append(t_['samples'] - t_['dcl'])
        # Pages that fold the sample search text after showing the samples mark when that is done.
        idx = tp.evaluate("performance.getEntriesByName('pdac-sample-index-ready')[0]?.startTime ?? null")
        if idx is not None: indexes.append(idx - t_['dcl'])
        tp.close()
    timings['dom_ready_with_first_results_ms'] = round(statistics.median(loads))
    timings['sample_unpack_until_samples_shown_ms'] = round(statistics.median(unpacks))
    if indexes: timings['sample_search_index_done_ms'] = round(statistics.median(indexes))
    tp = ctx.new_page(); tp.goto(URL); samples_ready(tp); settle(tp, 1500)
    for tab, queries in (('catalog', ['xenium', 'mouse organoid', 'GSE274673', 'pdac', '']),
                         ('samples', ['GSM9294399', 'naive nextseq', 'human', 'visium', ''])):
        tp.click(f'#{tab}-view'); settle(tp)
        per = {}
        for qtext in queries:
            vals = []
            for _ in range(3):
                tp.evaluate(KEY_JS, 'zzqqxx'); settle(tp, 250)
                vals.append(tp.evaluate(KEY_JS, qtext)); settle(tp, 250)
            per[qtext or '(empty: all)'] = round(statistics.median(vals))
        timings[f'keystroke_to_results_{tab}_ms'] = per
        tp.evaluate(KEY_JS, ''); settle(tp, 300)
        vals = []
        for _ in range(3):
            t0 = time.perf_counter(); download_rows(tp); vals.append((time.perf_counter() - t0) * 1000)
        timings[f'csv_all_{tab}_ms'] = round(statistics.median(vals))
    tp.close()

    # ---- Leave out, all assays in one dataset, public raw data, "T cell" search, added 2026-12-25 ----
    if pg.query_selector('#leave-out'):
        qb = fresh(); samples_ready(qb); settle(qb, 800)
        vals = lambda sel: qb.eval_on_selector(sel, 's => [...s.selectedOptions].map(o => o.value).filter(Boolean)')
        def ask(text):
            qb.fill('#ask-input', text); qb.click('#ask button[type=submit]'); settle(qb, 500)
            return count_in(qb)[0]
        def csv_col(name):
            rows = download_rows(qb); at = rows[0].index(name)
            return [(row[0], row[at]) for row in rows[1:]]
        n = ask('human scRNA-seq excluding cell lines')
        models = {v for _, v in csv_col('Model')}
        record('"excluding cell lines" leaves cell lines out', n and 'Cell line' not in models and vals('#model') == []
               and vals('#leave-out') == ['Model: Cell line'], [n, sorted(models)])
        qb.reload(); qb.wait_for_selector('#results >> *'); samples_ready(qb); settle(qb, 800)
        record('Leave out survives a reload', count_in(qb)[0] == n and vals('#leave-out') == ['Model: Cell line'], count_in(qb))
        qb.click('#samples-view'); settle(qb)
        models = {v for _, v in csv_col('Material (read from record)')}
        record('Leave out also works in Samples', models and 'Cell line' not in models, sorted(models))
        qb.click('#catalog-view'); settle(qb)
        ask('patients who did not receive chemotherapy')
        record('"did not receive chemotherapy" is treatment-naive, not left out',
               vals('#treatment') == ['Patient: treatment-naive'] and not vals('#leave-out'), vals('#treatment'))
        ask('scRNA-seq excluding neuroendocrine tumors')
        titles = csv_col('Title')
        record('other words to leave out go to the search with a minus sign', qb.input_value('#search') == '-neuroendocrine'
               and titles and not any('neuroendocrine' in t.lower() for _, t in titles), qb.input_value('#search'))

        n_both = ask('human datasets with both scRNA-seq and spatial transcriptomics')
        assays = {}
        for acc_id, v in csv_col('Assay'): assays.setdefault(acc_id, set()).add(v)
        record('"both scRNA-seq and spatial" gives only datasets with both', n_both and qb.is_checked('#all-assays')
               and all({'scRNA-seq', 'Spatial transcriptomics'} <= v for v in assays.values()) and len(assays) == n_both, n_both)
        url_b = qb.url
        qb.uncheck('#all-assays'); settle(qb)
        n_any = count_in(qb)[0]
        shared = fresh(url_b); samples_ready(shared); settle(shared, 800)
        record('unticking it shows datasets with either assay; a shared link keeps it', n_any > n_both == count_in(shared)[0], [n_both, n_any])
        shared.close()
        qb.click('#clear-all'); settle(qb)

        n_all, _ = count_in(qb)
        qb.select_option('#access', 'Public raw data'); settle(qb)
        n_pub, _ = count_in(qb)
        got = csv_col('Data access')
        ids = {acc_id for acc_id, _ in got}
        qb.check('#flag-raw'); settle(qb)
        n_raw, _ = count_in(qb)
        record('Public raw data includes GEO series with raw reads in SRA, and all of it counts as raw',
               'GSE205013' in ids and n_pub == n_raw < n_all and all('Public raw data' in v for _, v in got), [n_pub, n_raw])
        qb.click('#clear-all'); settle(qb)

        for tab in ('catalog', 'samples'):
            qb.click(f'#{tab}-view'); settle(qb)
            total, _ = count_in(qb)
            found = []
            for text in ('T cell', 'T cells', 'T-cell', 'T lymphocyte'):
                qb.fill('#search', text); settle(qb, 300); found.append(count_in(qb)[0])
            qb.fill('#search', 'cell'); settle(qb, 300)
            record(f'"T cell" is one term, not the letter t ({tab})', len(set(found)) == 1 and 0 < found[0] < count_in(qb)[0] / 3, [found, count_in(qb)[0], total])
            qb.fill('#search', ''); settle(qb, 300)
        qb.close()

    # ---- Study summaries under the title, added 2026-12-25 ----
    if pg.query_selector('.study-summary'):
        sm = fresh(); samples_ready(sm); settle(sm, 800)
        def find(text):
            sm.fill('#search', text); settle(sm, 400)
            return count_in(sm)[0]
        rows = download_rows(sm)
        acc_at, sum_at, title_at = (rows[0].index(x) for x in ('Accession', 'Study summary', 'Title'))
        summaries = {r[acc_at]: r[sum_at] for r in rows[1:]}
        bad = [a for a, t in summaries.items() if len(t) < 40 or 'No summary has been written' in t]
        record('every dataset has a study summary (page and CSV)', summaries and not bad, [len(summaries), bad[:5]])
        note = re.compile(r'Open values|[Ss]creening note|curat|annotations? (was|were)|Amir|Claude|ChatGPT|GEO samples \(')
        noted = [a for a, t in summaries.items() if note.search(t)]
        record('summaries have no notes about the curation', not noted, noted[:5])
        find('GSE205013')
        card = sm.locator('#results .entry').first
        record('the summary is under the title', card.locator('.study-summary').inner_text() == summaries['GSE205013']
               and 'annotations were checked' not in card.inner_text(), card.inner_text()[:200])
        card.locator('h3 button').click(); sm.wait_for_selector('dialog[open]')
        text = sm.inner_text('#detail-content')
        record('details show the summary first and the curation note last', summaries['GSE205013'] in text
               and text.index(summaries['GSE205013']) < text.lower().index('curation note'), text[-200:])
        sm.keyboard.press('Escape')
        # Patient study facts: shown in the details and the CSV, with a label on values the authors did not state.
        def facts(accession):
            find(accession); sm.locator('#results .entry h3 button').first.click(); sm.wait_for_selector('dialog[open]')
            tables = sm.locator('.patient-facts')
            text = tables.first.inner_text() if tables.count() else ''
            chips = sm.locator('#detail-content .chip.inferred').count()
            sm.keyboard.press('Escape')
            return text, chips
        inferred, stated, mouse = facts('GSE233293'), facts('GSE205013'), facts('GSE207938')
        record('patient studies show their facts, and only inferred values have the label',
               'inferred' in inferred[0] and inferred[1] > 1 and 'Biopsy or resection' in stated[0] and stated[1] == 0 and mouse == ('', 0),
               [inferred[1], stated[1], mouse])
        find('GSE233293'); one = download_rows(sm); row = dict(zip(one[0], one[1]))
        record('the CSV has the patient study facts and says what is inferred', row.get('Patient study: Treatment before sampling') == 'Untreated (inferred, low confidence)'
               and row.get('Patient therapy inferred, not stated by authors', '').startswith('Inferred. ')
               and row.get('Patient study: People or donors') == '13', [row.get('Patient study: Treatment before sampling'), row.get('Patient study: People or donors')])
        # 'tadalafil' is in the summary of a dataset and not in its title.
        only = [a for a, t in summaries.items() if 'tadalafil' in t.lower()]
        titles = {r[acc_at]: r[title_at] for r in rows[1:]}
        find('tadalafil'); got = {r[0] for r in download_rows(sm)[1:]}
        record('a word that is only in the summary finds the dataset', only and set(only) <= got
               and any('tadalafil' not in titles[a].lower() for a in only), [only, sorted(got)])
        n_all, n_left = find(''), find('-asks')
        n_asks = sum('asks' in t.lower() for t in summaries.values())
        record('words to leave out are not looked up in the summary', n_asks > 100 and n_left > n_all - n_asks / 2, [n_all, n_asks, n_left])
        n = find('xenium'); order = [e.inner_text() for e in sm.query_selector_all('#results .entry .entry-meta .accession')]
        first = sm.locator('#results .entry').first.inner_text()
        record('datasets found only by their summary come after the others', 'Xenium' in first.replace(
               sm.locator('#results .entry').first.locator('.study-summary').inner_text(), ''), [n, order[:3]])
        sm.close()

    # ---- Ask AI, two columns, page size beside Sort, separate sections, Methods with Show more, added 2026-12-25 ----
    # The AI providers are replaced by stand-ins: no key and no money is used.
    if pg.query_selector('#ai'):
        ai = fresh(); samples_ready(ai); settle(ai, 600)
        order = ai.evaluate("['.hero', '#browse', '#catalog', '#ai', '#contribute', '#methods'].map(s => document.querySelector(s).getBoundingClientRect().top)")
        nested = ai.evaluate("!!document.querySelector('#catalog #ai, #catalog #contribute, #catalog #browse, #ai #contribute')")
        record('each section stands on its own, in order', order == sorted(order) and not nested, [order, nested])
        lefts = ai.eval_on_selector_all('#results .entry', 'els => [...new Set(els.map(e => Math.round(e.getBoundingClientRect().left)))]')
        record('studies are in two columns on a wide screen', len(lefts) == 2, lefts)
        tops = ai.evaluate("['#sort-button', '#per-page-button'].map(s => document.querySelector(s).getBoundingClientRect().top)")
        record('results per page sits beside Sort', abs(tops[0] - tops[1]) < 12, tops)
        short = not ai.is_visible('#methods-more')
        ai.click('#methods-toggle')
        record('Methods start short and Show more opens them', short and ai.is_visible('#methods-more')
               and ai.get_attribute('#methods-toggle', 'aria-expanded') == 'true')
        cors = {'access-control-allow-origin': '*', 'access-control-allow-headers': '*'}
        look = 'Let me look. {"search": {"species": ["Human"], "platform": ["Xenium"]}}'
        final = 'Two fit:\n- **GSE274673** is open\n- GSE999999999 is invented\n<img src=x onerror="window.hacked=1">'
        chat = lambda t: {'choices': [{'message': {'content': t}, 'finish_reason': 'stop'}]}
        stand_ins = {
            'anthropic': ('https://api.anthropic.com/**', {'data': [{'id': 'test'}]}, lambda t: {'content': [{'type': 'text', 'text': t}], 'stop_reason': 'end_turn'}),
            'openai': ('https://api.openai.com/**', {'data': [{'id': 'gpt-test'}]}, chat),
            'google': ('https://generativelanguage.googleapis.com/**', {'models': [{'name': 'models/gemini-test', 'supportedGenerationMethods': ['generateContent']}]},
                       lambda t: {'candidates': [{'content': {'role': 'model', 'parts': [{'text': t}]}, 'finishReason': 'STOP'}]}),
            'openrouter': ('https://openrouter.ai/**', {'data': [{'id': 'any/test'}]}, chat)}
        bad, seen = [], []
        for name, (url, models, reply) in stand_ins.items():
            def answer(route, *, name=name, models=models, reply=reply):
                body = route.request.post_data or ''
                seen.append((name, route.request.url, json.dumps(route.request.headers), body))
                route.fulfill(status=200, headers=cors, content_type='application/json',
                              body=json.dumps(models if not body else reply(final if 'GSE274673' in body else look)))
            ai.route(url, answer)
            ai.select_option('#ai-provider', name); ai.fill('#ai-key', 'SECRET-' + name); ai.click('#ai-connect')
            ai.wait_for_selector('#ai-ready:not([hidden])')
            ai.fill('#ai-question', 'Which Xenium datasets are there?'); ai.press('#ai-question', 'Enter')
            ai.wait_for_function("document.querySelector('#ai-send').textContent === 'Ask' && document.querySelector('#ai-log .a')")
            text = ai.inner_text('#ai-log')
            if not (re.search(r'Searched: Human, Xenium\. Found \d+ datasets', text) and 'Two fit' in text and 'GSE999999999 (not in PancHub)' in text
                    and len(ai.query_selector_all('#ai-log .a button')) == 1): bad.append([name, text[:200]])
            if ai.evaluate("(JSON.stringify(localStorage) + document.documentElement.outerHTML + location.href + document.querySelector('#ai-key').value).includes('SECRET')"):
                bad.append([name, 'key left on the page'])
            ai.click('#ai-forget')
        record('Ask AI looks up the catalog and answers, with every provider', not bad and not ai.evaluate('window.hacked'), bad)
        record('an AI key goes only to its own provider, in a header', seen and all('SECRET-' + n in h and 'SECRET' not in u + b_ for n, u, h, b_ in seen))
        ai.fill('#ai-key', 'SECRET-saved'); ai.check('#ai-remember'); ai.click('#ai-connect'); ai.wait_for_selector('#ai-ready:not([hidden])')
        ai.reload(); ai.wait_for_selector('#ai-status', state='attached')
        kept = ai.evaluate("JSON.stringify(localStorage).includes('SECRET-saved')")
        ai.wait_for_selector('#ai-ready:not([hidden])'); ai.click('#ai-forget')
        record('Remember keeps the key; Delete my key removes it', kept and not ai.evaluate("JSON.stringify(localStorage).includes('SECRET')"))
        ai.close()

    # ---- The Ask box keeps the topic, short numbers, drugs and dataset IDs (Role 4), added 2026-12-25 ----
    if pg.query_selector('#ask-input'):
        qk = fresh(); samples_ready(qk); settle(qk, 1200)
        def asked(text):
            qk.fill('#ask-input', text); qk.click('#ask button[type=submit]'); settle(qk, 500)
            ids = [e.inner_text() for e in qk.query_selector_all('#results .entry .accession')]
            return count_in(qk)[0], qk.input_value('#search'), qk.inner_text('#ask-result'), ids
        plain, same = asked('macrophages in human'), asked('What is known about macrophages in human tumors?')
        lost = asked('macrophages in human zzqqxx')
        record('question words and one unknown word do not remove the topic', 0 < plain[0] < 100 and same[0] == plain[0] == lost[0]
               and 'zzqqxx' in lost[2] and lost[1] == 'macrophages', [plain[0], same[0], lost[0], lost[1]])
        short = [asked(q)[1] for q in ('PD-1', 'PANC-1', 'PANC 1', 'IL-6')]
        n_20 = asked('human scRNA-seq with 20 patients')
        record('short numbers in names are kept, other numbers are not', short == ['pd-1', 'panc-1', 'panc-1', 'il-6'] and n_20[1] == '', [short, n_20[1]])
        drugs = [asked('patients treated with ' + d) for d in ('losartan', 'FOLFIRINOX', 'chemotherapy')]
        record('"treated with" keeps the drug name', drugs[0][1] == 'losartan' and drugs[1][1] == 'folfirinox' and drugs[2][1] == ''
               and 0 < drugs[0][0] < drugs[2][0] and qk.input_value('#treatment') == 'Patient: treated before sampling', [d[:2] for d in drugs])
        found = [asked(q)[3][:1] for q in ('Where can I download GSE140628?', 'Is GSE140628 human Xenium data?', 'data of phs003229.v1.p1?',
                                           'paper PMID 36781852 data', 'doi 10.6084/m9.figshare.28299497')]
        none = asked('Where can I download GSE999999999?')
        record('an identifier inside a question is found', found == [['GSE140628'], ['GSE140628'], ['phs003229.v1.p1'], ['GSE205013'], ['10.6084/m9.figshare.28299497']]
               and none[0] == 0 and 'not in PancHub' in none[2], [found, none[0]])
        qk.close()

    # ---- Two spellings, one answer (Role 4), added 2026-12-25 ----
    if pg.query_selector('#ask-input'):
        qs = fresh(); samples_ready(qs); settle(qs, 1200)
        def boxed(text):
            qs.fill('#search', text); settle(qs, 250)
            return count_in(qs)[0]
        def asked_n(text):
            qs.fill('#ask-input', text); qs.click('#ask button[type=submit]'); settle(qs, 250)
            n = count_in(qs)[0]; qs.click('#clear-all'); settle(qs, 100)
            return n
        pairs = [('IPMN', 'IPMNs'), ('CD8 T cell', 'CD8+ T cells'), ('Treg', 'regulatory T cells'), ('PANC-1', 'PANC1'), ('MIA PaCa-2', 'MiaPaCa2'),
                 ('PD-L1', 'PDL1'), ('IL-6', 'interleukin 6'), ('TP53', 'p53'), ('TGF-beta', 'TGFb'), ('tumor microenvironment', 'tumour microenvironment'),
                 ('cerulein', 'caerulein'), ('macrophage', 'macrophages'), ('CAF', 'cancer-associated fibroblasts'), ('TAM', 'tumor-associated macrophages'),
                 ('EMT', 'epithelial-to-mesenchymal transition'), ('PNET', 'pancreatic neuroendocrine tumors'), ('chemoresistance', 'chemo-resistance'), ('PSC', 'pancreatic stellate cells')]
        uneven = [[a, b, how.__name__, x, y] for a, b in pairs for how in (boxed, asked_n) for x, y in [(how(a), how(b))] if x != y or not x]
        record('two spellings of one name find the same datasets', not uneven, uneven)
        apart = [boxed(q) for q in ('IL-1', 'IL-10', 'CD4', 'CD45')]
        record('a short number is not found inside a longer one', apart[1] < apart[0] and apart[2] < apart[3], apart)
        qs.close()

    # ---- Sizes, years, short words, typing mistakes, healthy donors (Role 4), added 2026-12-25 ----
    if pg.query_selector('#ask-input'):
        qm = fresh(); samples_ready(qm); settle(qm, 1200)
        def answer(text):
            qm.fill('#ask-input', text); qm.click('#ask button[type=submit]'); settle(qm, 250)
            out = [count_in(qm)[0], qm.input_value('#search'), qm.inner_text('#ask-result')]
            qm.click('#clear-all'); settle(qm, 100)
            return out
        def typed(text):
            qm.fill('#search', text); settle(qm, 250)
            return count_in(qm)[0]
        plain, sized = answer('human scRNA-seq patients'), answer('human scRNA-seq with more than 20 patients')
        record('patient numbers are not searched as words, and the page says so', plain[0] == sized[0] > 0 and sized[1] == '' and 'no numbers of patients' in sized[2], [plain[0], sized[:2]])
        years = [answer(q)[0] for q in ('2021 to 2024 human scRNA-seq', '2021-2024 human scRNA-seq', '2021\u20132024 human scRNA-seq')]
        record('a year range works with a hyphen and a dash', years[0] > 0 and len(set(years)) == 1, years)
        peri, naive = answer('peritoneal metastasis'), answer('patients not treated with chemotherapy')
        record('peritoneal metastasis and "not treated with" set filters only', 'Peritoneum / ascites' in peri[2] and peri[1] == '' and 'treatment-naive' in naive[2] and naive[1] == '', [peri[:2], naive[:2]])
        short = {q: typed(q) for q in ('pig', 'epigenetic', 'rat', 'infiltrating', 'iKras', 'transcriptomics', 'omics')}
        record('a short word is not found inside another word', 0 < short['pig'] < 10 and 0 < short['rat'] < 10 and short['iKras'] > 0 and short['omics'] >= short['transcriptomics'] > 0, short)
        wrong = [('xenuim', 'xenium'), ('neutrophills', 'neutrophils'), ('fibroblats', 'fibroblasts'), ('organiod', 'organoid'), ('spacial', 'spatial'), ('humam', 'human')]
        read = [answer(w) for w, _ in wrong]
        right = answer('periostin human')
        record('the Ask box corrects typing mistakes and says so, not rare names', all('\u201c' + good + '\u201d' in r[2] and r[0] > 0 for (_, good), r in zip(wrong, read)) and 'was read as' not in right[2], [r[0] for r in read])
        typed('neutrophills')
        hint = qm.query_selector('.empty-hint button')
        offered = hint.inner_text() if hint else ''
        if hint:
            hint.click(); settle(qm, 300)
        record('the search box offers "Did you mean" when nothing is found', offered == 'neutrophils' and qm.input_value('#search') == 'neutrophils' and count_in(qm)[0] > 0, offered)
        qm.fill('#search', ''); settle(qm, 250)
        donors = ['Must include' in answer('normal human pancreas ' + i)[2] for i in ('GSE340918', 'GSE286782', 'GSE172855')]
        normal = answer('normal human pancreas')
        record('healthy donor pancreas counts as normal tissue', all(donors) and 'Must include' in normal[2] and normal[0] > 60, [donors, normal[0]])
        qm.close()

    # ---- Bugs of the second researcher test (Role 4), added 2026-12-25 ----
    if pg.query_selector('#ask-input'):
        q2 = fresh(); samples_ready(q2); settle(q2, 1200)
        def reply(text):
            q2.fill('#ask-input', text); q2.click('#ask button[type=submit]'); settle(q2, 250)
            out = [count_in(q2)[0], q2.input_value('#search'), ' '.join(q2.inner_text('#ask-result').split())]
            q2.click('#clear-all'); settle(q2, 100)
            return out
        def box_n(text):
            q2.fill('#search', text); settle(q2, 250)
            n = count_in(q2)[0]; q2.fill('#search', ''); settle(q2, 100)
            return n
        two = {q: reply(q) for q in ('human and mouse scRNA-seq', 'Visium or Xenium human', 'organoids or cell lines', 'lung and liver metastases')}
        one = [reply('human scRNA-seq')[0], reply('mouse scRNA-seq')[0]]
        record('both choices of a question are used', all(' or ' in r[2] and r[0] > 0 for r in two.values()) and two['human and mouse scRNA-seq'][0] > max(one), [[r[0] for r in two.values()], one])
        ids = [reply('GSE205013')[0], reply('GSE155698')[0], reply('GSE205013 and GSE155698')[0], box_n('GSE205013, GSE155698')]
        record('several identifiers are looked up together', ids[2] == ids[3] and max(ids[:2]) < ids[2] <= ids[0] + ids[1], ids)
        kept = [reply(q) for q in ('POSTN human', 'sequencing depth human', 'xenuim', 'humam scRNA-seq')]
        record('gene names and ordinary words are not "corrected"', 'was read as' not in kept[0][2] + kept[1][2] and 'was read as' in kept[2][2] and 'was read as' in kept[3][2], [k[2][:120] for k in kept[:2]])
        ctrl = [reply(q) for q in ('control mice', 'quality control human scRNA-seq', 'healthy controls human', 'largest mouse cohort', 'PANC-1 treated with gemcitabine')]
        record('"control", "cohort" and treated cell lines are read by their context', 'Lab model: untreated' in ctrl[0][2] and 'Donor' not in ctrl[1][2] and 'Donor or control' in ctrl[2][2]
               and 'Patient specimen' not in ctrl[3][2] and 'Lab model: treated' in ctrl[4][2] and all(c[0] > 0 for c in ctrl), [c[0] for c in ctrl])
        raw, gene = reply('raw count matrix human snRNA-seq'), reply('Which cells express CEACAM5 in human tumors?')
        record('a raw count matrix is a processed file; weak words are not kept without the gene', 'Raw reads' not in raw[2] and 'Processed data files' in raw[2] and gene[1] == '' and 'left out' in gene[2].lower(), [raw[0], gene[:2]])
        place = [box_n('Germany'), reply('mouse data from Germany')[0], box_n('Stanford'), box_n('TNF-\u03b1'), box_n('TNF-alpha')]
        record('country, institute and Greek letters can be searched', place[0] > 30 and 0 < place[1] < place[0] and place[2] > 10 and place[3] == place[4] > 0, place)
        neither, never = reply('neither human nor mouse'), reply('human smokers versus never smokers')
        record('"neither" leaves out both, "never" leaves out nothing', 'Species: Human, Species: Mouse' in neither[2] and 'Leave out' not in never[2], [neither[0], never[0]])
        # Daily test of 26 Dec 2026
        pdac = [reply(q)[2] for q in ('neuroendocrine tumors not PDAC human', 'human scRNA-seq not mouse')]
        record('"not PDAC human" keeps human', 'Species: Human' in pdac[0] and 'Leave out: Species' not in pdac[0] and 'Leave out: Species: Mouse' in pdac[1], pdac[0][:120])
        both = [reply(q) for q in ('KPC mice treated with anti-CTLA-4 versus control', 'mice treated with gemcitabine or control', 'control mice')]
        record('"treated versus control" asks for both groups', all('Treated and untreated samples' in r[2] and 'Lab model' not in r[2] and r[0] > 0 for r in both[:2]) and 'Lab model: untreated' in both[2][2], [r[:2] for r in both])
        sites = [reply(q) for q in ('spleen and blood of mice', 'blood, spleen and liver of mice', 'liver metastasis')]
        record('two tissues in a question are both used', 'Blood / PBMC or Spleen' in sites[0][2].replace('Spleen or Blood / PBMC', 'Blood / PBMC or Spleen') and all(w in sites[1][2] for w in ('Spleen', 'Blood / PBMC', 'Liver')) and 'Tissue: Liver metastasis' in sites[2][2], [r[0] for r in sites])
        mixed = [reply('GSE155698, PMID 36781852')[0], box_n('GSE155698 PMID 36781852'), reply('GSE155698')[0], reply('Which datasets come from Korea with Visium?')[1], reply('IL33 & PD1')[1], reply('come & go')[1]]
        record('a PubMed number beside an accession is used; "&" and "come" are not search words', mixed[0] == mixed[1] > mixed[2] and mixed[3] == 'korea' and '&' not in mixed[4] + mixed[5], mixed)
        # Daily test of 27 Dec 2026
        studies = [json.loads(line.rstrip(',')) for line in html.read_text().split('const patientStudies = [')[1].split('\n];')[0].splitlines() if line.startswith('{')]
        missed = []
        for word in ('Frozen', 'FFPE'):
            kept_so = [s['series'][0] for s in studies if word in s['preservation']][::4]
            missed += [word + ' ' + i for i in kept_so if box_n(i) and not box_n(word + ' ' + i)]
        record('the search finds the patient facts', len(studies) > 100 and not missed and reply('author cell labels human')[0] >= 30, missed)
        either = [reply(q) for q in ('human scRNA-seq or Visium', 'human scRNA-seq', 'human Visium', 'human Visium and scRNA-seq', 'Visium or Xenium human')]
        record('"scRNA-seq or Visium" keeps all scRNA-seq datasets', either[0][0] > either[1][0] and 'all spatial data is shown' in either[0][2] and 'Technology: Visium' in either[3][2] and 'Visium or Xenium' in either[4][2], [r[0] for r in either])
        noted = [reply(i)[2] for i in ('GSE226829', 'GSE99999999')]
        record('an accession of the curation notes is not called missing', 'curation notes' in noted[0] and 'not in PancHub' not in noted[0] and 'not in PancHub' in noted[1], [n[:140] for n in noted])
        # Daily test of 28 Dec 2026
        topic = [reply(q) for q in ('human IPMN spatial and scRNA-seq', 'human IPMN Visium and scRNA-seq', 'cachexia snRNA-seq and scRNA-seq', 'human spatial and scRNA-seq')]
        record('two assays do not push the topic out of the question', all('any of them are shown' in r[2] and r[0] > 0 for r in topic[:3]) and [r[1] for r in topic[:3]] == ['ipmn', 'ipmn', 'cachexia'] and 'Each dataset has all these assays' in topic[3][2], [r[:2] for r in topic])
        atac = [reply(q) for q in ('organoids scRNA-seq and ATAC-seq gemcitabine', 'mouse scRNA-seq or ATAC-seq', 'mouse scRNA-seq', 'mouse scRNA-seq and ATAC-seq')]
        record('"ATAC-seq" beside another assay is kept', 'or ATAC-seq' in atac[0][2] and atac[0][0] > 0 and atac[1][0] > atac[2][0] > atac[3][0] > 0 and 'seq' not in atac[0][1], [r[:2] for r in atac])
        # Daily test of 29 Dec 2026
        nots = [reply(q) for q in ('human scRNA-seq but not with Xenium', 'treated human but not with chemotherapy', 'patients without chemotherapy', 'mice not treated with gemcitabine')]
        record('"not with" leaves out what follows', 'Leave out: Technology: Xenium' in nots[0][2] and nots[1][1] == '-chemotherapy' and 'treated before sampling' in nots[1][2] and 'treatment-naive' in nots[2][2] and 'Lab model: untreated' in nots[3][2] and all(r[0] > 0 for r in nots), [r[:2] for r in nots])
        general = [reply(q) for q in ('human tumors processed matrix', 'human tumors processed data', 'extracellular matrix human', 'patients under 50')]
        record('"matrix" is a file, "under 50" is an age', general[0][0] == general[1][0] > 100 and general[2][1] == 'extracellular matrix' and general[3][1] == '' and 'the age of the patients' in general[3][2], [r[:2] for r in general])
        # Daily test of 30 Dec 2026
        either = [reply(q) for q in ('either macrophages or neutrophils mouse', 'macrophages mouse', 'neutrophils mouse', 'macrophages and neutrophils mouse', 'T cells or B cells human Visium')]
        record('"or" between two topics finds either one', either[0][1] == 'macrophages|neutrophils' and either[4][1] == 't-cells|b-cells'
               and either[0][0] == either[1][0] + either[2][0] - either[3][0] and box_n('macrophages|neutrophils') > either[0][0], [r[:2] for r in either])
        order = [reply(q) for q in ('primary and metastatic tumors human', 'metastatic and primary tumors human', 'primary or metastatic tumors human', 'liver metastases and primary tumors human')]
        record('the order of "primary" and "metastatic" does not matter', order[0][0] == order[1][0] > 0 and 'Primary tumour and metastasis' in order[1][2] and 'Primary PDAC or Metastatic PDAC' in order[2][2] and 'Liver metastasis' in order[3][2] and not any(r[1] for r in order), [r[:2] for r in order])
        # Daily test of 31 Dec 2026
        before = [reply(q) for q in ('patients before chemotherapy', 'patients before treatment', 'patients after chemotherapy', 'patients before and after chemotherapy')]
        record('"before chemotherapy" means untreated', before[0][0] == before[1][0] > 0 and 'treatment-naive' in before[0][2] and 'treated before sampling' in before[2][2] and 'Treated and untreated' in before[3][2] and not any(r[1] for r in before), [r[:2] for r in before])
        ductal = [reply(q) for q in ('ductal cells', 'ductal cells mouse', 'pancreatic ductal adenocarcinoma human', 'human')]
        record('"ductal cells" is a cell type', ductal[0][1] == 'ductal-cells' and 0 < ductal[1][0] < ductal[0][0] < 100 and ductal[2][0] == ductal[3][0], [r[:2] for r in ductal])
        year = [reply(q) for q in ('human tumors published in 2024', 'human tumors published in 2025', 'human tumors published in 2024 or 2025', 'human tumors 2025 or 2024')]
        record('"2024 or 2025" is both years', year[0][0] + year[1][0] == year[2][0] == year[3][0] and not year[2][1], [r[:2] for r in year])
        raw = [reply(q) for q in ('human scRNA-seq with raw FASTQ files', 'human scRNA-seq raw data')]
        record('"raw FASTQ files" are raw reads', raw[0][0] == raw[1][0] > 100 and not raw[0][1], [r[:2] for r in raw])
        lesion = [reply(q) for q in ('IPMN or PanIN spatial', 'PanIN and IPMN human', 'PanIN or ADM mouse', 'liver metastases or primary tumors')]
        record('"or" between a tissue and a topic finds either one', lesion[0][1] == 'ipmn|panin' and lesion[1][1] == 'ipmn' and 'or Acinar ductal metaplasia' in lesion[2][2] and 'Primary PDAC or Liver metastasis' in lesion[3][2], [r[:2] for r in lesion])
        # Daily test of 1 Jan 2027
        liver = [reply(q) for q in ('non-liver metastases', 'metastases but not liver', 'metastases without liver metastases', 'metastases', 'human tissue but not liver')]
        record('"not liver" beside metastases means liver metastases', liver[0][0] == liver[1][0] == liver[2][0] > 0 and liver[0][0] < liver[3][0] and all('Leave out: Tissue: Liver metastasis' in r[2] for r in liver[:3]) and 'Liver metastasis' not in liver[4][2], [r[:2] for r in liver])
        now = q2.evaluate('new Date().getFullYear()')
        when = [reply(q)[2] for q in ('human data from this year', 'human data from last year', 'human data in the last year')]
        record('"this year" follows the calendar', f'{now} or later' in when[0] and f'public: {now - 1} ' in when[1] + ' ' and 'or later' not in when[1] and f'{now - 1} or later' in when[2], [w[:120] for w in when])
        cells = [reply(q) for q in ('macrophages but no T cells mouse', 'macrophages mouse', 'macrophages without T cells', 'organoids without cell lines human')]
        record('a cell type can be left out, and the species after it stays', cells[0][1] == 'macrophages -t-cells' and 'Species: Mouse' in cells[0][2] and 0 < cells[0][0] < cells[1][0] and cells[2][1] == 'macrophages -t-cells' and 'Species: Human' in cells[3][2] and 'Not used' not in cells[0][2], [r[:2] for r in cells])
        graft = [reply(q)[2] for q in ('orthotopic tumors treated with anti-PD-1', 'syngeneic tumors treated with gemcitabine', 'patients treated with gemcitabine')]
        record('orthotopic tumors are a lab model', all('Lab model: treated' in g for g in graft[:2]) and 'Patient: treated' in graft[2], [g[:120] for g in graft])
        # AND, OR, NOT, quotes and brackets in the search box, 30 Dec 2026
        both, either, first, second, minus = [box_n(q) for q in ('macrophages neutrophils', 'macrophages|neutrophils', 'macrophages', 'neutrophils', 'macrophages -neutrophils')]
        words = [box_n(q) for q in ('macrophages AND neutrophils', 'macrophages and neutrophils', 'macrophages OR neutrophils', 'macrophages or neutrophils', 'macrophages NOT neutrophils', 'macrophages but not neutrophils')]
        record('the search box reads AND, OR and NOT', words == [both, both, either, either, minus, minus] and first + second - both == either and 0 < both < minus < first, [both, either, first, second, minus, words])
        groups = [box_n(q) for q in ('(macrophages OR neutrophils) AND fibroblasts', 'fibroblasts AND macrophages OR neutrophils', '(fibroblasts AND macrophages) OR neutrophils', 'fibroblasts NOT (macrophages OR neutrophils)', 'fibroblasts -macrophages -neutrophils')]
        record('brackets in the search box make groups', groups[0] == groups[1] < groups[2] and groups[3] == groups[4] > 0 and groups[0] > 0, groups)
        exact = [box_n(q) for q in ('"single cell atlas"', 'single cell atlas', '"atlas single cell"', '\u201csingle cell atlas\u201d', '"T cells" OR "B cells"', '"T cells"')]
        record('quotes in the search box find the exact words', 0 < exact[0] < exact[1] and exact[2] < exact[0] == exact[3] and exact[4] > exact[5] > 0, exact)
        odd = [box_n(q) for q in ('macrophages OR', '(macrophages', 'macrophages)', 'NOT', '"macrophages', '()', 'GSE205013 or GSE155698', 'GSE205013 GSE155698')]
        record('unfinished searches still work', odd[0] == odd[1] == odd[2] == odd[4] == first and odd[3] == odd[5] > 800 and odd[6] == odd[7] > 0, odd)
        q2.close()

    record('no console errors after role 4 checks', not errors, errors[:5])
    b.close()

summary = {'file': str(html), 'load_ms': load_ms, 'search_ms': search_ms, 'timings': timings, 'checks': results}
(out / 'results.json').write_text(json.dumps(summary, indent=2))
for r in results:
    print(('PASS' if r['ok'] else 'FAIL'), '-', r['check'], '|', r['detail'])
print('TIMINGS', json.dumps(timings))
sys.exit(0 if all(r['ok'] for r in results) else 1)
