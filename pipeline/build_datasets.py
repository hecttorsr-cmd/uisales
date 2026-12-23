"""Utah Inflatables dashboard: rebuild the sales datasets from the ERS Google Sheet and push them to Supabase.

Usage
  Daily job (GitHub Actions):  python build_datasets.py
      needs env GOOGLE_SA_JSON, SHEET_ID, SUPABASE_URL, SUPABASE_SERVICE_KEY
  Local test with an Excel copy: python build_datasets.py --xlsx ERS_Dashboard_4.xlsx --out out_dir [--asof 2026-12-11]
"""
import argparse, datetime as dt, json, os, sys
import numpy as np
import pandas as pd
from bi_classify import classify

SEGS = ['SMB', 'Education', 'Corporate', 'Consumer', 'Faith', 'Public Sector', 'Community', 'Events/Resale', 'Healthcare']
MN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
MFULL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
NEED = ['Order Id', 'Firstname', 'Lastname', 'Email', 'Phone', 'Start Datetime', 'Contents', 'Username', 'Activation Datetime', 'Company Name', 'Total']


# ---------------------------------------------------------------- loading
def load_xlsx(path):
    xl = pd.ExcelFile(path)
    frames = {n: pd.read_excel(path, sheet_name=n) for n in xl.sheet_names if n.startswith(('Old ERS', 'New ERS'))}
    cell = pd.read_excel(path, sheet_name='Dashboard', header=None, nrows=1).iloc[0, 9]
    return frames, cell


def _serial_to_dt(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return pd.Timestamp('1899-12-30') + pd.to_timedelta(float(v), unit='D')
    return pd.to_datetime(v, errors='coerce')


def rows_to_frame(values):
    """Google Sheets API values (first row = header) -> DataFrame."""
    if not values:
        return pd.DataFrame()
    head = values[0]
    n = len(head)
    body = [(r + [None] * (n - len(r)))[:n] for r in values[1:]]  # pad short rows, drop stray cells to the right of the header
    df = pd.DataFrame(body, columns=head)
    df = df.replace('', np.nan)
    for c in ('Start Datetime', 'Activation Datetime'):
        if c in df.columns:
            df[c] = df[c].map(_serial_to_dt)
    return df


def load_google(sheet_id, sa_json):
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    creds = service_account.Credentials.from_service_account_info(
        json.loads(sa_json), scopes=['https://www.googleapis.com/auth/spreadsheets.readonly'])
    s = AuthorizedSession(creds)
    base = f'https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}'
    meta = s.get(base, params={'fields': 'sheets.properties.title'}); meta.raise_for_status()
    titles = [x['properties']['title'] for x in meta.json()['sheets']]
    want = [t for t in titles if t.startswith(('Old ERS', 'New ERS'))]
    frames = {}
    for t in want:
        r = s.get(f'{base}/values/{requests_quote(t)}', params={'valueRenderOption': 'UNFORMATTED_VALUE', 'dateTimeRenderOption': 'SERIAL_NUMBER'})
        r.raise_for_status()
        frames[t] = rows_to_frame(r.json().get('values', []))
    r = s.get(f'{base}/values/Dashboard!J1', params={'valueRenderOption': 'UNFORMATTED_VALUE', 'dateTimeRenderOption': 'SERIAL_NUMBER'})
    cell = r.json().get('values', [[None]])[0][0] if r.ok else None
    return frames, cell


def requests_quote(t):
    from urllib.parse import quote
    return quote(f"'{t}'", safe='')


def prepare(frames):
    parts = []
    for name, df in frames.items():
        if df.empty:
            continue
        miss = [c for c in NEED if c not in df.columns]
        if miss:
            raise SystemExit(f'Sheet "{name}" is missing columns {miss}. Did someone rename or move a column?')
        x = df[NEED].copy(); x['sheet'] = name; parts.append(x)
    d = pd.concat(parts, ignore_index=True)
    d['act'] = pd.to_datetime(d['Activation Datetime'], errors='coerce')
    d['start'] = pd.to_datetime(d['Start Datetime'], errors='coerce')
    d['Total'] = pd.to_numeric(d['Total'], errors='coerce')
    d = d.dropna(subset=['act', 'start', 'Total']).copy()
    cls = [classify('' if pd.isna(c) else c, '' if pd.isna(e) else e) for c, e in zip(d['Company Name'], d['Email'])]
    d['tipo'] = [c[0] for c in cls]; d['sub'] = [c[1] for c in cls]; d['seg'] = [c[2] for c in cls]
    d['ey'] = d.start.dt.year
    d['key'] = d['Company Name'].fillna('').astype(str).str.lower().str.replace(r'[^a-z0-9 ]', '', regex=True).str.strip()
    d['key'] = np.where(d.key == '', d.Email.astype(str).str.lower().str.strip(), d.key)
    d['am'] = d.act.dt.month; d['ay'] = d.act.dt.year; d['em'] = d.start.dt.month
    return d


# ---------------------------------------------------------------- datasets
def build(d, asof):
    Y = asof.year; Y1, Y2 = Y - 1, Y - 2
    CM, CD = asof.month, asof.day
    cutoff = lambda y: pd.Timestamp(y, CM, CD) + pd.Timedelta(days=1)
    out = {}
    # kpi
    K = {}
    for y in (Y2, Y1, Y):
        x = d[(d.ey == y) & (d.act < cutoff(y))]; full = d[d.ey == y]
        ahead = d[(d.ey == y) & (d.act < pd.Timestamp(y, 1, 1))]
        K[y] = dict(rev=round(x.Total.sum(), 2), orders=int(len(x)), ticket=round(x.Total.mean(), 2), full=round(full.Total.sum(), 2), ahead=round(ahead.Total.sum(), 2), aheadorders=int(len(ahead)))
    rows = []
    for y in (Y2, Y1, Y):
        k = K[y]; r = dict(year=y, sales_ytd=k['rev'], orders_ytd=k['orders'], avg_order=k['ticket'], full_year_sales=k['full'], booked_before_jan1=k['ahead'], booked_before_jan1_orders=k['aheadorders'])
        if y == Y:
            p, o = K[Y1], K[Y2]
            r.update({f'diff_vs_{Y1}': None})
            r.pop(f'diff_vs_{Y1}')
            r.update(diff_vs_2025=round(k['rev'] - p['rev'], 2), pct_vs_2025=round((k['rev'] / p['rev'] - 1) * 100, 1), diff_vs_2024=round(k['rev'] - o['rev'], 2), pct_vs_2024=round((k['rev'] / o['rev'] - 1) * 100, 1),
                     orders_pct_vs_2025=round((k['orders'] / p['orders'] - 1) * 100, 1), avg_pct_vs_2025=round((k['ticket'] / p['ticket'] - 1) * 100, 1), ahead_pct_vs_2025=round((k['ahead'] / p['ahead'] - 1) * 100, 1))
        rows.append(r)
    out['kpi'] = rows
    # pace
    days = pd.date_range('2001-01-01', '2001-12-31'); cum = {}
    for y in (Y2, Y1, Y):
        x = d[d.ey == y].copy()
        x['md'] = x.act.map(lambda t: pd.Timestamp(2001, t.month, t.day) if not (t.month == 2 and t.day == 29) else pd.Timestamp(2001, 2, 28))
        x.loc[x.act < pd.Timestamp(y, 1, 1), 'md'] = pd.Timestamp(2000, 12, 31)
        s = x.groupby('md').Total.sum(); arr = []; run = float(s.get(pd.Timestamp(2000, 12, 31), 0))
        for dd in days:
            run += float(s.get(dd, 0)); arr.append(round(run, 0))
        if y == Y:
            last = pd.Timestamp(2001, CM, CD); arr = [a if dd <= last else None for a, dd in zip(arr, days)]
        cum[y] = arr
    out['pace'] = [dict(day=dd.strftime('%b %d'), y2024=a, y2025=b, y2026=c) for dd, a, b, c in zip(days, cum[Y2], cum[Y1], cum[Y])]
    # seasonality (booking month, 4 full years before Y) and event-month profile
    SEA, EV = {}, {}
    for s in SEGS:
        x = d[(d.seg == s) & (d.ay.between(Y - 4, Y - 1))]
        m = x.groupby(['ay', 'am']).Total.sum().unstack(fill_value=0).reindex(columns=range(1, 13), fill_value=0)
        SEA[s] = [round(float(v), 0) for v in m.mean()]
        x = d[(d.seg == s) & (d.ey.between(Y - 3, Y - 1))]
        m = x.groupby(['ey', x.start.dt.month]).Total.sum().unstack(fill_value=0).reindex(columns=range(1, 13), fill_value=0)
        EV[s] = [round(float(v), 0) for v in m.mean()]
    rows = []
    for n in SEGS:
        tot = sum(SEA[n])
        for i in range(12):
            rows.append(dict(segment=n, month=i + 1, month_name=MN[i], avg_booked=SEA[n][i], share_of_year=round(SEA[n][i] / tot * 100, 1) if tot else 0, avg_event_sales=EV[n][i]))
    out['season'] = rows
    # segments
    S = []; tot26 = None
    seg = {}
    for s in SEGS:
        r = {}
        for y in (Y2, Y1, Y):
            x = d[(d.ey == y) & (d.act < cutoff(y)) & (d.seg == s)]; ah = d[(d.ey == y) & (d.act < pd.Timestamp(y, 1, 1)) & (d.seg == s)]
            mt = d[(d.seg == s) & (d.act >= pd.Timestamp(y, CM, 1)) & (d.act < cutoff(y))]
            r[y] = dict(rev=round(x.Total.sum(), 0), orders=int(len(x)), ahead=round(ah.Total.sum(), 0), mtd=round(float(mt.Total.sum()), 0))
        seg[s] = r
    tot = sum(seg[s][Y]['rev'] for s in SEGS)
    for s in SEGS:
        a, b, c = seg[s][Y2], seg[s][Y1], seg[s][Y]
        S.append(dict(segment=s, sales_2026=c['rev'], sales_2025=b['rev'], sales_2024=a['rev'], diff_vs_2025=c['rev'] - b['rev'], pct_vs_2025=round((c['rev'] / b['rev'] - 1) * 100, 1) if b['rev'] else None,
                      diff_vs_2024=c['rev'] - a['rev'], pct_vs_2024=round((c['rev'] / a['rev'] - 1) * 100, 1) if a['rev'] else None, orders_2026=c['orders'], orders_2025=b['orders'],
                      avg_order_2026=round(c['rev'] / c['orders'], 0) if c['orders'] else None, avg_order_2025=round(b['rev'] / b['orders'], 0) if b['orders'] else None,
                      share_2026=round(c['rev'] / tot * 100, 1), booked_before_jan1_2026=c['ahead'], booked_before_jan1_2025=b['ahead'], booked_before_jan1_2024=a['ahead'],
                      mtd_2026=c['mtd'], mtd_2025=b['mtd'], mtd_2024=a['mtd'], month_full_avg_2022_25=SEA[s][CM - 1]))
    S.sort(key=lambda r: r['diff_vs_2025'])
    out['segments'] = S
    # winter list
    bkY = set(d[d.ey == Y].key); rows = []
    for s in SEGS:
        x = d[(d.seg == s) & (d.am.isin([11, 12, 1, 2])) & (d.ay.isin([Y2, Y1])) & (d.ey >= d.ay)].sort_values('act', ascending=False)  # newest contact details first
        g = x.groupby('key').agg(name=('Company Name', lambda v: next((a for a in v if isinstance(a, str) and a.strip()), '')), first=('Firstname', 'first'), last=('Lastname', 'first'), email=('Email', 'first'), phone=('Phone', 'first'),
                                 rev=('Total', 'sum'), n=('Total', 'size'), lastbook=('act', 'max'), lastevent=('start', 'max'), sub=('sub', 'first')).reset_index()
        g['already'] = g.key.isin(bkY)
        g['label'] = np.where(g.name.str.strip() != '', g.name, (g['first'].fillna('') + ' ' + g['last'].fillna('')).str.strip())
        g = g.sort_values('rev', ascending=False)
        for _, r in g.head(12).iterrows():
            rows.append(dict(segment=s, client=r.label, subsegment=r['sub'], winter_sales=round(r.rev, 0), bookings=int(r.n), last_booked=r.lastbook.strftime('%Y-%m-%d'), last_event=r.lastevent.strftime('%Y-%m-%d'),
                             email=str(r.email), phone=str(r.phone) if pd.notna(r.phone) else '', booked_2026_events='Yes' if r.already else 'No'))
    out['winter'] = rows
    # monthly vs last year
    rows = []
    for seg_name in ['All'] + SEGS:
        x = d if seg_name == 'All' else d[d.seg == seg_name]
        for m in range(1, 13):
            r = {'segment': seg_name, 'month': m}
            for y in (Y2, Y1, Y):
                e = x[(x.ey == y) & (x.act < cutoff(y)) & (x.em == m)]
                r[f'ev_{y}'] = round(float(e.Total.sum()), 0); r[f'evo_{y}'] = int(len(e))
                lim = cutoff(y) if m == CM else pd.Timestamp(y + 1, 1, 1)
                b = x[(x.ay == y) & (x.am == m) & (x.act < lim)]
                bs = b[b.ey == y]; bn = b[b.ey == y + 1]
                r[f'bs_{y}'] = round(float(bs.Total.sum()), 0); r[f'bso_{y}'] = int(len(bs))
                r[f'bn_{y}'] = round(float(bn.Total.sum()), 0) if y < Y else None
                r[f'bsf_{y}'] = round(float(x[(x.ay == y) & (x.am == m) & (x.ey == y)].Total.sum()), 0) if y < Y else None  # full month, for context
            rows.append(r)
    out['monthly'] = rows
    # meta for the page
    out['meta'] = [dict(asof=asof.strftime('%Y-%m-%d'), asof_label=asof.strftime('%b %-d, %Y'), cut_label=asof.strftime('%b %-d'), month=CM, month_name=MFULL[CM - 1], month_label=f'{MN[CM - 1]} 1-{CD}',
                        year=Y, winter_years=f'{Y2} or {Y1}', updated_at=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), latest_booking=d.act.max().strftime('%Y-%m-%d'))]
    return out


def clean(o):
    return json.loads(json.dumps(o, default=str, allow_nan=False)) if True else o


def push(datasets, url, key):
    import requests
    body = [dict(name=k, rows=v, updated_at=dt.datetime.now(dt.timezone.utc).isoformat()) for k, v in datasets.items()]
    hdr = {'apikey': key, 'Content-Type': 'application/json', 'Prefer': 'resolution=merge-duplicates,return=minimal'}
    if key.startswith('eyJ'):  # legacy JWT-style key; the new sb_secret_ keys go in the apikey header only
        hdr['Authorization'] = 'Bearer ' + key
    r = requests.post(url.rstrip('/') + '/rest/v1/datasets?on_conflict=name', headers=hdr, data=json.dumps(body, allow_nan=False), timeout=120)
    if r.status_code >= 300:
        raise SystemExit(f'Supabase refused the update: {r.status_code} {r.text[:300]}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--xlsx'); ap.add_argument('--out'); ap.add_argument('--asof')
    a = ap.parse_args()
    if a.xlsx:
        frames, cell = load_xlsx(a.xlsx)
    else:
        for v in ('GOOGLE_SA_JSON', 'SHEET_ID', 'SUPABASE_URL', 'SUPABASE_SERVICE_KEY'):
            if not os.environ.get(v):
                raise SystemExit(f'Missing secret/env var {v}')
        frames, cell = load_google(os.environ['SHEET_ID'], os.environ['GOOGLE_SA_JSON'])
    d = prepare(frames)
    asof = pd.Timestamp(a.asof) if a.asof else (_serial_to_dt(cell) if cell is not None and not pd.isna(cell) else pd.Timestamp.now(tz='America/Denver').tz_localize(None))
    asof = pd.Timestamp(asof).normalize()
    # sanity checks so a broken sheet never overwrites good data
    if len(d) < 15000:
        raise SystemExit(f'Only {len(d)} orders were read (expected about 22,000). Not updating.')
    if d.ey.max() < asof.year:
        print(f'WARNING: no events dated {asof.year} found.')
    if asof.year != 2026:
        print('WARNING: the page labels are written for 2026; update index.html and this script for the new year.')
    out = {k: clean(v) for k, v in build(d, asof).items()}
    print({k: len(v) for k, v in out.items()}, 'as of', asof.date(), 'orders', len(d))
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        for k, v in out.items():
            json.dump(v, open(os.path.join(a.out, k + '.json'), 'w'))
    else:
        push(out, os.environ['SUPABASE_URL'], os.environ['SUPABASE_SERVICE_KEY'])
        print('Supabase updated.')


if __name__ == '__main__':
    main()
