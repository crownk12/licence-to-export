"""Revision analyses on the pair-year Cox models (referee A, comments 3 and 4).

An-1  US vs non-US licensor: equality tests and exposure counts      -> tab_licensor_tests.csv, tab_licensor_exposure.csv
An-2  Common sample (1,016 pairs), stratified without external data  -> tab_common_sample.csv
An-3  Proportional hazards for the licence; strata that inform it    -> tab_ph_test.csv, tab_strata_info.csv
An-4  Calendar time (period dummies; calendar-time scale)            -> tab_calendar_time.csv
An-5  Treatment definitions (non-absorbing, same-year, delivery)     -> tab_treatment_def.csv, tab_licence_timing.csv
An-7  Military expenditure dropped or frozen before first licence    -> tab_no_milex.csv

Inputs (from the main chain): panel_yearly_base.csv, panel_country_category.csv, deals_clean.csv, ext_panel.csv
Run after analysis_maddison.py. Bootstrap replications: first argument (default 200).
"""
import sys
import warnings
import numpy as np
import pandas as pd
from scipy.stats import norm
from lifelines import CoxTimeVaryingFitter

warnings.filterwarnings("ignore")
B = int(sys.argv[1]) if len(sys.argv) > 1 else 200
END = 2025
WEST_EU = {'United Kingdom', 'France', 'Germany', 'Italy', 'Netherlands', 'Sweden', 'Switzerland', 'Spain', 'Belgium',
           'Austria', 'Norway', 'Denmark', 'Finland', 'Czechia', 'Poland'}


def bloc_of(s):
    return 'US' if s == 'United States' else ('USSR/Russia' if s == 'Russia' else ('W.Europe' if s in WEST_EU else 'Other'))


# ---------------------------------------------------------------- data
tv = pd.read_csv("panel_yearly_base.csv")
tv['year'] = (tv.cohort + tv.t0).astype(int)
ext = pd.read_csv("ext_panel.csv")
ext_l = ext[['lineage', 'year', 'log_milex', 'log_gdp_m', 'log_gdppc_m']].rename(columns={'lineage': 'country'})
ext_l['year'] = ext_l.year + 1                      # value at t-1 attached to year t
tv = tv.merge(ext_l, on=['country', 'year'], how='left')
tv['lic_US'] = (tv.bloc == 'US').astype(int)
tv['lic_nonUS'] = ((tv.lic == 1) & (tv.bloc != 'US')).astype(int)
for b in ['W.Europe', 'USSR/Russia', 'Other']:
    tv[f'lic_{b}'] = (tv.bloc == b).astype(int)

INT = ['platform', 'weapon', 'cohort_c', 'log_cum_tiv', 'n_cat']          # Table 1 col 2 covariates other than the licence
EXTM = ['log_gdp_m', 'log_gdppc_m', 'log_milex']
sub = tv.dropna(subset=EXTM).copy()                                        # Table 1 cols 4-5 sample

deals = pd.read_csv("deals_clean.csv")
st = deals[deals.recipient_type == 'state']
l1 = st[st.lic_L1 == 1].copy()
l1['id'] = l1.recipient_lineage + '|' + l1.category
pc = pd.read_csv("panel_country_category.csv")
pc['id'] = pc.country + '|' + pc.category


def fit(d, covs, strata=None):
    """penalizer=0 (REVISION_BRIEF 4-2). If Newton-Raphson fails with the default step it is refitted with a
    smaller step; the maximum is the same (checked for the one model where this happens)."""
    X = d[['id', 't0', 't1', 'ev'] + covs + ([strata] if strata else [])]
    try:
        m = CoxTimeVaryingFitter(penalizer=0)
        m.fit(X, id_col='id', start_col='t0', stop_col='t1', event_col='ev', strata=strata)
    except np.linalg.LinAlgError:
        print(f"    (refitted with step_size=0.25: {covs[:3]} strata={strata})")
        m = CoxTimeVaryingFitter(penalizer=0)
        m.fit(X, id_col='id', start_col='t0', stop_col='t1', event_col='ev', strata=strata, fit_options={'step_size': 0.25})
    return m


def vcov(m):
    V = pd.DataFrame(np.asarray(m.variance_matrix_), index=m.params_.index, columns=m.params_.index)
    assert np.allclose(np.sqrt(np.diag(V)), m.summary['se(coef)'].values), "variance matrix order"
    return V


def hr(m, k):
    s = m.summary.loc[k]
    return dict(HR=s['exp(coef)'], lo=s['exp(coef) lower 95%'], hi=s['exp(coef) upper 95%'], p=s['p'], coef=s['coef'], se=s['se(coef)'])


def base_row(d, label, m, k='lic', **extra):
    return dict(spec=label, var=k, **hr(m, k), n_pairs=d.id.nunique(), events=int(d.ev.sum()),
                n_countries=d.country.nunique(), **extra)


def check(label, got, want, tol=0.005):
    ok = abs(round(got, 2) - want) < tol
    print(f"  check {label}: {got:.3f} vs {want} -> {'OK' if ok else 'MISMATCH'}")
    if not ok:
        raise SystemExit(f"baseline mismatch: {label}")


# ================================================================ An-1
print("An-1 licensor tests")
rows, cnt = [], []
specs = [('Table 4 sample (external controls), pooled', sub, INT + EXTM, None),
         ('Table 4 sample (external controls), country strata', sub, INT + EXTM, 'country'),
         ('Full sample (internal controls, Table 1 col 2), pooled', tv, INT, None),
         ('Full sample (internal controls, Table 1 col 3), country strata', tv, INT, 'country')]
models = {}
for label, d, covs, strata in specs:
    m = fit(d, ['lic_US', 'lic_nonUS'] + covs, strata)
    models[label] = m
    b, V = m.params_, vcov(m)
    diff = b['lic_US'] - b['lic_nonUS']
    se = np.sqrt(V.loc['lic_US', 'lic_US'] + V.loc['lic_nonUS', 'lic_nonUS'] - 2 * V.loc['lic_US', 'lic_nonUS'])
    u, n = hr(m, 'lic_US'), hr(m, 'lic_nonUS')
    rows.append(dict(spec=label, HR_US=u['HR'], lo_US=u['lo'], hi_US=u['hi'], p_US=u['p'],
                     HR_nonUS=n['HR'], lo_nonUS=n['lo'], hi_nonUS=n['hi'], p_nonUS=n['p'],
                     ratio_US_to_nonUS=np.exp(diff), ratio_lo=np.exp(diff - 1.96 * se), ratio_hi=np.exp(diff + 1.96 * se),
                     wald_chi2=(diff / se) ** 2, wald_p=2 * (1 - norm.cdf(abs(diff / se))), test='model-based Wald, 1 df',
                     n_pairs=d.id.nunique(), events=int(d.ev.sum())))
check('Table 4 US pooled', rows[0]['HR_US'], 0.91); check('Table 4 non-US pooled', rows[0]['HR_nonUS'], 2.47)
check('Table 4 US strata', rows[1]['HR_US'], 1.17); check('Table 4 non-US strata', rows[1]['HR_nonUS'], 1.38)

# country-cluster bootstrap of the US - non-US difference (pooled, Table 4 sample)
rng = np.random.default_rng(2026)
groups = {c: g for c, g in sub.groupby('country')}
cts = np.array(list(groups))
covs = ['lic_US', 'lic_nonUS'] + INT + EXTM
draws = []
for _ in range(B):
    parts = []
    for k, c in enumerate(rng.choice(cts, size=len(cts), replace=True)):
        g = groups[c].copy(); g['id'] = g['id'] + f"#{k}"; parts.append(g)
    try:
        p_ = fit(pd.concat(parts), covs).params_
        draws.append(p_['lic_US'] - p_['lic_nonUS'])
    except Exception:
        pass
draws = np.array(draws)
d0 = np.log(rows[0]['ratio_US_to_nonUS'])
rows.append(dict(spec='Table 4 sample (external controls), pooled', ratio_US_to_nonUS=np.exp(d0),
                 ratio_lo=np.exp(np.percentile(draws, 2.5)), ratio_hi=np.exp(np.percentile(draws, 97.5)),
                 wald_chi2=(d0 / draws.std(ddof=1)) ** 2, wald_p=2 * (1 - norm.cdf(abs(d0 / draws.std(ddof=1)))),
                 test=f'country-cluster bootstrap ({len(draws)} draws); percentile CI, normal-approximation p',
                 n_pairs=sub.id.nunique(), events=int(sub.ev.sum())))
pd.DataFrame(rows).to_csv("tab_licensor_tests.csv", index=False)
print(pd.DataFrame(rows)[['spec', 'test', 'HR_US', 'HR_nonUS', 'ratio_US_to_nonUS', 'ratio_lo', 'ratio_hi', 'wald_p']].round(3).to_string(index=False))

# exposure counts in the estimation samples; bloc = bloc of the pair's first licensor
cut = l1.id.map(pc.set_index('id').first_export).fillna(END + 1)
lic_blocs = l1[l1.order_year < cut].groupby('id').supplier_lineage.agg(lambda s: set(map(bloc_of, s)))   # licences ordered before first export
for sname, d in [('Table 4 sample (external controls)', sub), ('Full sample', tv)]:
    for g, col in [('United States', 'lic_US'), ('All other suppliers', 'lic_nonUS'), ('  Western Europe', 'lic_W.Europe'),
                   ('  USSR/Russia', 'lic_USSR/Russia'), ('  Other', 'lic_Other')]:
        mk = d[col] == 1
        ids = d.loc[mk, 'id'].unique()
        cnt.append(dict(sample=sname, licensor_group=g.strip(), exposed_pairs=len(ids), exposed_countries=d.loc[mk, 'country'].nunique(),
                        exposed_pair_years=int(mk.sum()), events_while_exposed=int(d.loc[mk, 'ev'].sum()),
                        pairs_with_licences_from_more_than_one_bloc=int(sum(len(lic_blocs.get(i, set())) > 1 for i in ids))))
    mk = d.lic == 0
    cnt.append(dict(sample=sname, licensor_group='No licence in force (reference)', exposed_pairs=d.loc[mk, 'id'].nunique(),
                    exposed_countries=d.loc[mk, 'country'].nunique(), exposed_pair_years=int(mk.sum()),
                    events_while_exposed=int(d.loc[mk, 'ev'].sum()), pairs_with_licences_from_more_than_one_bloc=np.nan))
cnt = pd.DataFrame(cnt)
cnt.to_csv("tab_licensor_exposure.csv", index=False)
print(cnt.to_string(index=False))

# ================================================================ An-2
print("\nAn-2 common sample")
rows = []
for label, covs, strata, want in [('Pooled, internal controls only', INT, None, 1.88),
                                  ('Pooled, + external controls (Table 1 col 4)', INT + EXTM, None, 1.84),
                                  ('Country strata, internal controls only (new)', INT, 'country', None),
                                  ('Country strata, + external controls (Table 1 col 5)', INT + EXTM, 'country', 1.34)]:
    m = fit(sub, ['lic'] + covs, strata)
    r = base_row(sub, label, m); rows.append(r)
    if want:
        check(label, r['HR'], want)
out = pd.DataFrame(rows); out.to_csv("tab_common_sample.csv", index=False)
print(out[['spec', 'HR', 'lo', 'hi', 'p', 'n_pairs', 'events']].round(3).to_string(index=False))

# ================================================================ An-3
print("\nAn-3 proportional hazards")
rows = []
for d in (tv, sub):
    d['lic_x_logt'] = d.lic * np.log(d.t1)
    d['dur'] = pd.cut(d.t0, [-1, 9, 19, 1000], labels=['0-9', '10-19', '20+']).astype(str)
    for w in ['0-9', '10-19', '20+']:
        d[f'lic_d{w}'] = ((d.lic == 1) & (d.dur == w)).astype(int)
for label, d, covs, strata in [('Table 1 col 2 (pooled)', tv, INT, None), ('Table 1 col 3 (country strata)', tv, INT, 'country'),
                               ('Table 1 col 4 (pooled, external)', sub, INT + EXTM, None),
                               ('Table 1 col 5 (country strata, external)', sub, INT + EXTM, 'country')]:
    m = fit(d, ['lic', 'lic_x_logt'] + covs, strata)
    a, g = hr(m, 'lic'), hr(m, 'lic_x_logt')
    rows.append(dict(spec=label, test='licence x log(analysis time)', lic_coef=a['coef'], interaction_coef=g['coef'],
                     interaction_se=g['se'], interaction_p=g['p'],
                     HR_at_5y=np.exp(a['coef'] + g['coef'] * np.log(5)), HR_at_10y=np.exp(a['coef'] + g['coef'] * np.log(10)),
                     HR_at_20y=np.exp(a['coef'] + g['coef'] * np.log(20)), n_pairs=d.id.nunique(), events=int(d.ev.sum())))
    m = fit(d, ['lic_d0-9', 'lic_d10-19', 'lic_d20+'] + covs, strata)
    V = vcov(m); b = m.params_
    ks = ['lic_d0-9', 'lic_d10-19', 'lic_d20+']
    R = np.array([[1, -1, 0], [1, 0, -1]]); bb = b[ks].values; VV = V.loc[ks, ks].values
    chi2 = float((R @ bb) @ np.linalg.inv(R @ VV @ R.T) @ (R @ bb))
    from scipy.stats import chi2 as chi2d
    e = {k: hr(m, k) for k in ks}
    rows.append(dict(spec=label, test='licence by years since first import (0-9, 10-19, 20+); Wald test of equality, 2 df',
                     interaction_p=1 - chi2d.cdf(chi2, 2), wald_chi2=chi2,
                     HR_0_9=e['lic_d0-9']['HR'], lo_0_9=e['lic_d0-9']['lo'], hi_0_9=e['lic_d0-9']['hi'],
                     HR_10_19=e['lic_d10-19']['HR'], lo_10_19=e['lic_d10-19']['lo'], hi_10_19=e['lic_d10-19']['hi'],
                     HR_20p=e['lic_d20+']['HR'], lo_20p=e['lic_d20+']['lo'], hi_20p=e['lic_d20+']['hi'],
                     events_licensed_0_9=int(d.loc[d['lic_d0-9'] == 1, 'ev'].sum()), events_licensed_10_19=int(d.loc[d['lic_d10-19'] == 1, 'ev'].sum()),
                     events_licensed_20p=int(d.loc[d['lic_d20+'] == 1, 'ev'].sum()), n_pairs=d.id.nunique(), events=int(d.ev.sum())))
out = pd.DataFrame(rows); out.to_csv("tab_ph_test.csv", index=False)
print(out.drop(columns=[c for c in out.columns if c.startswith(('lo_', 'hi_'))]).round(3).to_string(index=False))


def strata_info(d, label):
    """Which countries, pairs and events inform the licence coefficient in a country-stratified Cox model.
    An event informs the licence coefficient if its risk set (same country, at risk at that analysis time)
    contains both licensed and unlicensed pair-years."""
    by_c = d.groupby('country').agg(var=('lic', lambda s: s.nunique() > 1), ev=('ev', 'sum'), pairs=('id', 'nunique'),
                                    lic_pairs=('lic', lambda s: 0))
    lic_pairs = d[d.lic == 1].groupby('country').id.nunique()
    by_c['lic_pairs'] = lic_pairs.reindex(by_c.index).fillna(0).astype(int)
    inf_events, inf_lic_events, inf_c, inf_pairs = 0, 0, set(), set()
    for c, g in d.groupby('country'):
        if g.lic.nunique() < 2 or g.ev.sum() == 0:
            continue
        for _, e in g[g.ev == 1].iterrows():
            rs = g[(g.t0 < e.t1) & (g.t1 >= e.t1)]
            if rs.lic.nunique() > 1:
                inf_events += 1; inf_lic_events += int(e.lic == 1); inf_c.add(c); inf_pairs.update(rs.id)
    simple = by_c[by_c['var'] & (by_c.ev > 0)]
    return [dict(model=label, definition='all countries in the estimation sample', countries=len(by_c), pairs=int(by_c.pairs.sum()), events=int(by_c.ev.sum())),
            dict(model=label, definition='countries with at least one event', countries=int((by_c.ev > 0).sum()), pairs=int(by_c.loc[by_c.ev > 0, 'pairs'].sum()), events=int(by_c.ev.sum())),
            dict(model=label, definition='countries with within-country variation in the licence (licence switches on while at risk in some pair)', countries=int(by_c['var'].sum()),
                 pairs=int(by_c.loc[by_c['var'], 'pairs'].sum()), events=int(by_c.loc[by_c['var'], 'ev'].sum()), licensed_pairs=int(by_c.loc[by_c['var'], 'lic_pairs'].sum())),
            dict(model=label, definition='... and at least one event (strata that can inform the licence coefficient)', countries=len(simple), pairs=int(simple.pairs.sum()),
                 events=int(simple.ev.sum()), licensed_pairs=int(simple.lic_pairs.sum())),
            dict(model=label, definition='events whose risk set contains licensed and unlicensed pair-years (exact)', countries=len(inf_c), pairs=len(inf_pairs),
                 events=inf_events, events_in_licensed_pairs=inf_lic_events)]


rows = strata_info(tv, 'Table 1 col 3') + strata_info(sub, 'Table 1 col 5')
out = pd.DataFrame(rows); out.to_csv("tab_strata_info.csv", index=False)
print(out.to_string(index=False))

# ================================================================ An-4 (calendar time)
print("\nAn-4 calendar time")
rows = []
for d in (tv, sub):
    d['period'] = (d.year.clip(lower=1950) // 10 * 10)
    for p in sorted(d.period.unique())[1:]:
        d[f'per{p}'] = (d.period == p).astype(int)
    d['t0c'] = d.year - 1939.0
    d['t1c'] = d.t0c + (d.t1 - d.t0)
    for k, (a, b_) in {'dur5_9': (5, 9), 'dur10_19': (10, 19), 'dur20p': (20, 1000)}.items():
        d[k] = d.t0.between(a, b_).astype(int)
    for a in range(5, 40, 5):
        d[f'd5_{a}'] = d.t0.between(a, a + 4).astype(int)
    d['d5_40'] = (d.t0 >= 40).astype(int)
    d['cdec'] = d.country + '_' + d.period.astype(str)
PER = [c for c in tv.columns if c.startswith('per') and c != 'period']
PERs = [c for c in sub.columns if c.startswith('per') and c != 'period']
DUR = ['dur5_9', 'dur10_19', 'dur20p']                       # coarse duration bins (sensitivity only)
D5 = [f'd5_{a}' for a in range(5, 45, 5)]                     # 5-year bins of years since first import (ref. 0-4)
for label, d, covs, strata in [('Table 1 col 2 + calendar-decade dummies', tv, INT + PER, None),
                               ('Table 1 col 3 + calendar-decade dummies', tv, INT + PER, 'country'),
                               ('Table 1 col 4 + calendar-decade dummies', sub, INT + EXTM + PERs, None),
                               ('Table 1 col 5 + calendar-decade dummies', sub, INT + EXTM + PERs, 'country'),
                               ('Table 1 col 3 covariates, strata = country x calendar decade', tv, INT, 'cdec'),
                               ('Table 1 col 5 covariates, strata = country x calendar decade', sub, INT + EXTM, 'cdec')]:
    rows.append(base_row(d, label, fit(d, ['lic'] + covs, strata), time_scale='years since first import'))
CY = ['platform', 'weapon', 'log_cum_tiv', 'n_cat']
# On the calendar scale with country strata every risk set is one country in one year, so country-year covariates
# (import TIV, number of categories, GDP, Milex) are absorbed by the stratum baseline and are omitted.
for label, d, covs, strata in [('Calendar-year time scale, pooled; 5-year duration bins replace cohort', tv, CY + D5, None),
                               ('Calendar-year time scale, country strata; 5-year duration bins', tv, ['platform', 'weapon'] + D5, 'country'),
                               ('Calendar-year time scale, pooled, external controls; 5-year duration bins', sub, CY + D5 + EXTM, None),
                               ('Calendar-year time scale, country strata, external-data sample; 5-year duration bins', sub, ['platform', 'weapon'] + D5, 'country'),
                               ('Sensitivity: calendar scale, country strata; coarse duration bins (0-4, 5-9, 10-19, 20+)', tv, ['platform', 'weapon'] + DUR, 'country'),
                               ('Sensitivity: calendar scale, country strata, external-data sample; coarse duration bins', sub, ['platform', 'weapon'] + DUR, 'country'),
                               ('Sensitivity: calendar scale, country strata; no control for years since first import', tv, ['platform', 'weapon'], 'country')]:
    dd = d.rename(columns={'t0': 't0_dur', 't1': 't1_dur', 't0c': 't0', 't1c': 't1'})
    rows.append(base_row(dd, label, fit(dd, ['lic'] + covs, strata), time_scale='calendar year (delayed entry at first import)'))
out = pd.DataFrame(rows); out.to_csv("tab_calendar_time.csv", index=False)
print(out[['spec', 'HR', 'lo', 'hi', 'p', 'n_pairs', 'events']].round(3).to_string(index=False))

# ================================================================ An-5
print("\nAn-5 treatment definitions")
orders = l1.groupby('id').order_year.apply(lambda s: np.sort(s.unique()))
deliv = l1.groupby('id').first_delivery.min()


def lic_from(d, rule, W=None):
    def f(r):
        o = orders.get(r.id)
        if o is None:
            return 0
        if rule == 'absorbing':
            return int(o[0] <= r.year)
        if rule == 'window':
            past = o[o <= r.year]
            return int(len(past) > 0 and r.year - past[-1] < W)
        if rule == 'delivery':
            dl = deliv.get(r.id)
            return int(pd.notna(dl) and dl <= r.year)
    return d.apply(f, axis=1)


tv['lic_rebuilt'] = lic_from(tv, 'absorbing')
assert (tv.lic_rebuilt == tv.lic).all(), "rebuilt absorbing licence differs from panel"
same_year = pc[(pc.first_lic == pc.first_export) & (pc.pre_exporter == 0)]
print("same-year licence and first export:", same_year[['country', 'category', 'first_lic', 'first_export']].to_dict('records'))
rows = []
for label, col in [('Absorbing from first licensed order (Table 1)', 'lic'),
                   ('Non-absorbing: on for 10 years after each licensed order', 'lic_w10'),
                   ('Non-absorbing: on for 15 years after each licensed order', 'lic_w15'),
                   ('Same-year licence and first export counted as licence first (2 pairs)', 'lic_same'),
                   ('Switched on at first delivery of a licensed order (production start)', 'lic_deliv'),
                   ('Switched on 5 years after first licensed order (Table 5)', 'lic_lag5')]:
    if col == 'lic_w10':
        tv[col] = lic_from(tv, 'window', 10)
    elif col == 'lic_w15':
        tv[col] = lic_from(tv, 'window', 15)
    elif col == 'lic_same':
        tv[col] = tv.lic
        tv.loc[tv.id.isin(same_year.id) & (tv.ev == 1), col] = 1
    elif col == 'lic_deliv':
        tv[col] = lic_from(tv, 'delivery')
    elif col == 'lic_lag5':
        tv[col] = ((tv.lic == 1) & (tv.year >= tv.id.map(pc.set_index('id').first_lic) + 5)).astype(int)
    for strata, slab in [(None, 'pooled, Table 1 col 2 covariates'), ('country', 'country strata, Table 1 col 3 covariates')]:
        m = fit(tv.rename(columns={'lic': 'lic_orig', col: 'lic'}) if col != 'lic' else tv, ['lic'] + INT, strata)
        dd = tv
        rows.append(dict(spec=f'{label}; {slab}', **hr(m, 'lic'), n_pairs=dd.id.nunique(), events=int(dd.ev.sum()),
                         licensed_pair_years=int(dd[col].sum()), events_while_licensed=int(dd.loc[dd[col] == 1, 'ev'].sum())))
out = pd.DataFrame(rows)
check('Table 1 col 2', out.HR[0], 2.10); check('Table 1 col 3', out.HR[1], 1.31)
out.to_csv("tab_treatment_def.csv", index=False)
print(out[['spec', 'HR', 'lo', 'hi', 'p', 'licensed_pair_years', 'events_while_licensed']].round(3).to_string(index=False))

# timing of licensed production relative to the order (tier-1 orders, state recipients)
lag = (l1.first_delivery - l1.order_year)
tim = [dict(measure='tier-1 orders (state recipients)', value=len(l1)),
       dict(measure='orders with a recorded delivery year', value=int(lag.notna().sum())),
       dict(measure='median years from order to first delivery', value=float(lag.median())),
       dict(measure='25th percentile', value=float(lag.quantile(.25))),
       dict(measure='75th percentile', value=float(lag.quantile(.75))),
       dict(measure='share delivered in the order year (%)', value=float((lag == 0).mean() * 100)),
       dict(measure='share delivered within 3 years (%)', value=float((lag[lag.notna()] <= 3).mean() * 100))]
lp = pc.set_index('id').loc[lambda x: x.index.isin(tv.id.unique()) & x.first_lic.notna()]
gap = deliv.reindex(lp.index) - lp.first_lic
tim += [dict(measure='licensed analysis pairs', value=len(lp)),
        dict(measure='  with a delivered licensed order', value=int(gap.notna().sum())),
        dict(measure='  median years from first licensed order to first delivery', value=float(gap.median())),
        dict(measure='  first delivery within 3 years of first licensed order (%)', value=float((gap[gap.notna()] <= 3).mean() * 100))]
pd.DataFrame(tim).to_csv("tab_licence_timing.csv", index=False)
print(pd.DataFrame(tim).round(2).to_string(index=False))

# ================================================================ An-7
print("\nAn-7 military expenditure")
first_lic_c = l1.groupby('recipient_lineage').order_year.min()
ext_c = ext_l.dropna(subset=['log_milex']).sort_values('year')
frozen, n_early = {}, 0
for c, y in first_lic_c.items():
    e = ext_c[ext_c.country == c]
    before = e[e.year <= y]
    if len(before):
        frozen[c] = (y, float(before.log_milex.iloc[-1]))       # last value for t-1 <= year before first licence
    elif len(e):
        frozen[c] = (y, float(e.log_milex.iloc[0])); n_early += 1
sub['log_milex_frozen'] = sub.log_milex
for c, (y, v) in frozen.items():
    sub.loc[(sub.country == c) & (sub.year > y), 'log_milex_frozen'] = v
print(f"  milex frozen at the value for the year of the first licence ({len(frozen)} countries; {n_early} licensed before Milex coverage use the first available year)")
gdp_only = tv.dropna(subset=['log_gdp_m', 'log_gdppc_m'])
rows = []
for label, d, covs, strata in [('Table 1 col 4 (reference)', sub, INT + EXTM, None),
                               ('Table 1 col 5 (reference)', sub, INT + EXTM, 'country'),
                               ('No military expenditure, same sample, pooled', sub, INT + ['log_gdp_m', 'log_gdppc_m'], None),
                               ('No military expenditure, same sample, country strata', sub, INT + ['log_gdp_m', 'log_gdppc_m'], 'country'),
                               ('No military expenditure, all pairs with GDP data, pooled', gdp_only, INT + ['log_gdp_m', 'log_gdppc_m'], None),
                               ('No military expenditure, all pairs with GDP data, country strata', gdp_only, INT + ['log_gdp_m', 'log_gdppc_m'], 'country'),
                               ("Military expenditure held at its value before the country's first licence, pooled", sub, INT + ['log_gdp_m', 'log_gdppc_m', 'log_milex_frozen'], None),
                               ("Military expenditure held at its value before the country's first licence, country strata", sub, INT + ['log_gdp_m', 'log_gdppc_m', 'log_milex_frozen'], 'country')]:
    m = fit(d, ['lic'] + covs, strata)
    mk = 'log_milex' if 'log_milex' in covs else ('log_milex_frozen' if 'log_milex_frozen' in covs else None)
    rows.append(base_row(d, label, m, **({f'HR_milex': hr(m, mk)['HR'], 'p_milex': hr(m, mk)['p']} if mk else {})))
out = pd.DataFrame(rows)
check('col 4', out.HR[0], 1.84); check('col 5', out.HR[1], 1.34)
out.to_csv("tab_no_milex.csv", index=False)
print(out[['spec', 'HR', 'lo', 'hi', 'p', 'n_pairs', 'events', 'HR_milex']].round(3).to_string(index=False))
