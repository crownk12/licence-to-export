"""An-4 (referee A, comment 4.3): is the within-country attenuation of the licence effect an artefact of the
non-collapsibility of hazard ratios?

Discrete-time models on the pair-year file (one row per pair and year at risk; outcome = first export in that year),
with annual dummies for years since first import (the discrete-time baseline hazard), estimated without and with
country fixed effects:
  - linear probability model (risk difference; collapsible)
  - logit and complementary log-log (non-collapsible), with average marginal effects of the licence
Attenuation is the ratio of the within-country to the pooled coefficient on the same sample.
Standard errors are clustered by country.  Output: tab_collapsible.csv
"""
import gc
import warnings
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf

warnings.filterwarnings("ignore")
tv = pd.read_csv("panel_yearly_base.csv")
tv['year'] = (tv.cohort + tv.t0).astype(int)
ext = pd.read_csv("ext_panel.csv")
ext_l = ext[['lineage', 'year', 'log_milex', 'log_gdp_m', 'log_gdppc_m']].rename(columns={'lineage': 'country'})
ext_l['year'] = ext_l.year + 1
tv = tv.merge(ext_l, on=['country', 'year'], how='left')
tv['dur'] = tv.t0.astype(int).clip(upper=40)                 # annual duration dummies, 40+ pooled
tv['cid'] = pd.factorize(tv.country)[0]                      # avoid patsy parsing of country names

COV = "lic + platform + weapon + cohort_c + log_cum_tiv + n_cat + C(dur)"
EXT = " + log_gdp_m + log_gdppc_m + log_milex"
samples = {
    'Full sample (Table 1 cols 1-3)': tv,
    'Full sample, countries with at least one first export': tv[tv.country.isin(tv.loc[tv.ev == 1, 'country'].unique())],
    'External-data sample (Table 1 cols 4-5)': tv.dropna(subset=['log_gdp_m', 'log_gdppc_m', 'log_milex']),
}


def clus(m, d):
    return dict(cov_type='cluster', cov_kwds={'groups': d.cid.values})


def ame(res, d):
    """Average marginal effect of switching the licence on, averaged over the licensed pair-years."""
    d1, d0 = d[d.lic == 1].copy(), d[d.lic == 1].copy()
    d0['lic'] = 0
    return float(np.mean(res.predict(d1) - res.predict(d0)))


rows = []
for sname, d in samples.items():
    d = d.copy()
    ex = EXT if 'External' in sname else ''
    base_rate = d.loc[d.lic == 0, 'ev'].mean()
    for model in ['LPM', 'Logit', 'Cloglog']:
        out = {}
        for fe, extra in [('pooled', ''), ('country FE', ' + C(cid)'), ('country FE + calendar-year FE', ' + C(cid) + C(year)')]:
            if model != 'LPM' and fe == 'country FE + calendar-year FE':
                continue
            dd = d
            if model != 'LPM' and fe != 'pooled':
                dd = d[d.country.isin(d.loc[d.ev == 1, 'country'].unique())]     # no-event countries are perfectly predicted
            f = f"ev ~ {COV}{ex}{extra}"
            if model == 'LPM':
                res = smf.ols(f, data=dd).fit(**clus(None, dd))
            else:
                link = sm.families.links.Logit() if model == 'Logit' else sm.families.links.CLogLog()
                res = smf.glm(f, data=dd, family=sm.families.Binomial(link=link)).fit(**clus(None, dd))
            b, se, p = res.params['lic'], res.bse['lic'], res.pvalues['lic']
            r = dict(sample=sname, model=model, fixed_effects=fe, coef=b, se=se, lo=b - 1.96 * se, hi=b + 1.96 * se, p=p,
                     converged=bool(getattr(res, 'converged', True)),
                     n_obs=int(res.nobs), n_countries=dd.country.nunique(), events=int(dd.ev.sum()),
                     baseline_rate_unlicensed=base_rate)
            if model == 'LPM':
                r['effect_scale'] = 'percentage points per year (coef x 100)'
                r['coef_x100'] = b * 100
                r['relative_to_baseline'] = b / base_rate
            else:
                r['effect_scale'] = 'odds ratio' if model == 'Logit' else 'hazard ratio (discrete-time)'
                r['exp_coef'], r['exp_lo'], r['exp_hi'] = np.exp(b), np.exp(b - 1.96 * se), np.exp(b + 1.96 * se)
                r['ame_licensed_pp'] = ame(res, dd) * 100
            out[fe] = r
            rows.append(r)
            del res; gc.collect()
        if 'country FE' in out:
            rows[-1 if model != 'LPM' else -2]['attenuation_ratio_FE_to_pooled'] = out['country FE']['coef'] / out['pooled']['coef']
            if model != 'LPM':
                rows[-1]['ame_ratio_FE_to_pooled'] = out['country FE']['ame_licensed_pp'] / out['pooled']['ame_licensed_pp']
        print(sname, model, {k: round(v['coef'], 4) for k, v in out.items()}, flush=True)

res = pd.DataFrame(rows)
res.to_csv("tab_collapsible.csv", index=False)
show = ['sample', 'model', 'fixed_effects', 'coef', 'p', 'coef_x100', 'exp_coef', 'ame_licensed_pp', 'attenuation_ratio_FE_to_pooled', 'ame_ratio_FE_to_pooled', 'n_countries', 'events']
print(res[[c for c in show if c in res.columns]].round(4).to_string(index=False))


# ---------------------------------------------------------------- within-country designs that differ in what they hold fixed
# (a) cloglog with country x duration-decade cells (country-specific duration profile, as in stratified Cox, but in
#     10-year bands); cells without any first export are perfectly predicted and dropped
# (b) LPM with country x duration-decade, country x 5-year period and country x calendar-year fixed effects
#     (two-way demeaning by alternating projections; country-year covariates are absorbed by the country-year FE)
from scipy.stats import norm


def demean(df, cols, fes, it=500, tol=1e-11):
    X = df[cols].astype(float).copy()
    for _ in range(it):
        old = X.values.copy()
        for fe in fes:
            X = X - X.groupby(df[fe].values).transform('mean')
        if np.max(np.abs(X.values - old)) < tol:
            break
    return X


def lpm_within(df, xcols, fes):
    Z = demean(df, ['ev'] + xcols, fes)
    y, X = Z['ev'].values, Z[xcols].values
    XtXi = np.linalg.inv(X.T @ X); b = XtXi @ X.T @ y; e = y - X @ b
    g = df.country.values; S = np.zeros((len(xcols), len(xcols)))
    for c in np.unique(g):
        mk = g == c; s = X[mk].T @ e[mk]; S += np.outer(s, s)
    G = len(np.unique(g)); n, k = X.shape
    V = XtXi @ S @ XtXi * (G / (G - 1)) * ((n - 1) / (n - k))
    i = xcols.index('lic')
    return b[i], np.sqrt(V[i, i])


rows2 = []
for sname, d in [('Full sample (Table 1 cols 1-3)', tv), ('External-data sample (Table 1 cols 4-5)', samples['External-data sample (Table 1 cols 4-5)'])]:
    d = d.copy()
    ex = ['log_gdp_m', 'log_gdppc_m', 'log_milex'] if 'External' in sname else []
    d['d10'] = (d.t0 // 10).clip(upper=4).astype(int)                       # 0-9, 10-19, 20-29, 30-39, 40+
    d['cell'] = d.cid.astype(str) + '_' + d.d10.astype(str)
    d['cell3'] = d.cid.astype(str) + '_' + (d.t0 // 10).clip(upper=2).astype(int).astype(str)   # 0-9, 10-19, 20+
    d['c_p5'] = d.country + '_' + (d.year // 5).astype(str)
    d['c_y'] = d.country + '_' + d.year.astype(str)
    for cc, band, K in [('cell', '0-9, 10-19, 20-29, 30-39, 40+', 4), ('cell3', '0-9, 10-19, 20+', 2)]:
        # band effects are spanned by the annual duration dummies: the first year of every band is the reference
        bnd = (d.t0 // 10).clip(upper=K).astype(int)
        d['durx'] = np.where(d.dur == 10 * bnd, 'ref', d.dur.astype(str))
        dd = d
        while True:   # drop perfectly predicted rows: cells and annual durations without both outcomes, until stable
            n0 = len(dd)
            for col in (cc, 'dur'):
                g_ = dd.groupby(col).ev.agg(['sum', 'size'])
                dd = dd[dd[col].isin(g_[(g_['sum'] > 0) & (g_['sum'] < g_['size'])].index)]
            if len(dd) == n0:
                break
        f = f"ev ~ lic + platform + weapon + cohort_c + log_cum_tiv + n_cat + C(durx, Treatment('ref')) + C({cc})" + ''.join(f' + {x}' for x in ex)
        r = smf.glm(f, data=dd, family=sm.families.Binomial(link=sm.families.links.CLogLog())).fit(cov_type='cluster', cov_kwds={'groups': dd.cid.values})
        b, se = r.params['lic'], r.bse['lic']
        bad = (not r.converged) or (not np.isfinite(se)) or (r.params.abs() > 30).any()
        note = 'not estimable: did not converge or parameters diverge' if bad else ''
        if bad:
            b = se = np.nan
        rows2.append(dict(sample=sname, model='Cloglog', fixed_effects=f'country x duration band ({band}); cells and durations with both outcomes', coef=b, se=se, note=note, converged=bool(r.converged),
                          lo=b - 1.96 * se, hi=b + 1.96 * se, p=np.nan if bad else r.pvalues['lic'], n_obs=len(dd), n_countries=dd.country.nunique(), events=int(dd.ev.sum()),
                          effect_scale='hazard ratio (discrete-time)', exp_coef=np.exp(b), exp_lo=np.exp(b - 1.96 * se), exp_hi=np.exp(b + 1.96 * se)))
        del r, dd; gc.collect()
    X = ['lic', 'platform', 'weapon', 'cohort_c', 'log_cum_tiv', 'n_cat'] + ex
    for lab, fes, xc in [('country x duration-decade + annual duration', ['cell', 'dur'], X),
                         ('country x 5-year period + annual duration', ['c_p5', 'dur'], X),
                         ('country x calendar year + annual duration (country-year covariates absorbed)', ['c_y', 'dur'], ['lic', 'platform', 'weapon', 'cohort_c'])]:
        b, se = lpm_within(d, xc, fes)
        rows2.append(dict(sample=sname, model='LPM', fixed_effects=lab, coef=b, se=se, lo=b - 1.96 * se, hi=b + 1.96 * se,
                          p=2 * (1 - norm.cdf(abs(b / se))), n_obs=len(d), n_countries=d.country.nunique(), events=int(d.ev.sum()),
                          effect_scale='percentage points per year (coef x 100)', coef_x100=b * 100))
    print(sname, [(r_['model'], r_['fixed_effects'][:30], round(r_.get('exp_coef', r_.get('coef_x100')), 3), round(r_['p'], 4)) for r_ in rows2[-5:]], flush=True)

res = pd.concat([res, pd.DataFrame(rows2)], ignore_index=True)
res.to_csv("tab_collapsible.csv", index=False)
print(pd.DataFrame(rows2)[['sample', 'model', 'fixed_effects', 'exp_coef', 'exp_lo', 'exp_hi', 'coef_x100', 'lo', 'hi', 'p']].round(4).to_string(index=False))
