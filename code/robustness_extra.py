"""Estimates reported in the paper that robustness.py does not produce:
Table 1 column 3 (country strata + cohort + internal controls), the Table 2 decomposition rows
(61 ever-licensee countries, pooled and stratified) and the 'licence counted from 5 years after
first order' variant (pooled and stratified). Also writes the full coefficient tables for
Table 1 columns 1-3.

Input : panel_yearly_base.csv (from robustness.py)
Output: tab_robustness_extra.csv, tab_table1_full.csv
"""
import pandas as pd
import numpy as np
import warnings
warnings.filterwarnings("ignore")
from lifelines import CoxTimeVaryingFitter

tv = pd.read_csv("panel_yearly_base.csv")
tv['year'] = (tv.cohort + tv.t0).astype(int)

BASE = ['lic', 'platform', 'weapon', 'cohort_c']
CTRL = BASE + ['log_cum_tiv', 'n_cat']


def fit(d, covs, strata=None, key='lic'):
    m = CoxTimeVaryingFitter(penalizer=0)
    m.fit(d[['id', 't0', 't1', 'ev'] + covs + ([strata] if strata else [])], id_col='id', start_col='t0',
          stop_col='t1', event_col='ev', strata=strata)
    s = m.summary
    return s, dict(var=key, HR=s.loc[key, 'exp(coef)'], lo=s.loc[key, 'exp(coef) lower 95%'],
                   hi=s.loc[key, 'exp(coef) upper 95%'], p=s.loc[key, 'p'], n_pairs=d.id.nunique(), events=int(d.ev.sum()))


rows, full = [], {}
s1, r = fit(tv, BASE); full['col1'] = s1
s2, r = fit(tv, CTRL); full['col2'] = s2
s3, r = fit(tv, CTRL, strata='country'); full['col3'] = s3
rows.append(dict(spec='Table 1 col 3: country strata + cohort + internal controls', **r))

# Table 2: countries with at least one pair in which the licence switched on while at risk
lic_countries = tv.loc[tv.lic == 1, 'country'].unique()
sub = tv[tv.country.isin(lic_countries)]
_, r = fit(sub, CTRL); rows.append(dict(spec=f'Ever-licensee countries only (n={len(lic_countries)}), pooled', **r))
_, r = fit(sub, CTRL, strata='country'); rows.append(dict(spec=f'Ever-licensee countries only (n={len(lic_countries)}), country strata', **r))

# licence counted from 5 years after the first licensed order
pc = pd.read_csv("panel_country_category.csv")
first_lic = pc.set_index(pc.country + '|' + pc.category).first_lic
tv['lic_lag5'] = ((tv.lic == 1) & (tv.year >= tv.id.map(first_lic) + 5)).astype(int)
_, r = fit(tv, ['lic_lag5'] + CTRL[1:], key='lic_lag5'); rows.append(dict(spec='Licence counted from 5 years after first order, pooled (Table 1 col 2 covariates)', **r))
_, r = fit(tv, ['lic_lag5'] + CTRL[1:], strata='country', key='lic_lag5'); rows.append(dict(spec='Licence counted from 5 years after first order, country strata', **r))

out = pd.DataFrame(rows)
print(out.round(3).to_string(index=False))
out.to_csv("tab_robustness_extra.csv", index=False)
pd.concat(full).to_csv("tab_table1_full.csv")
for k, s in full.items():
    print(f"\n{k}:\n", s[['exp(coef)', 'exp(coef) lower 95%', 'exp(coef) upper 95%', 'p']].round(3))
