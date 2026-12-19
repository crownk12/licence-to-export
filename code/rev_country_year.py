"""Revision analyses on the country-year panel (referee A, comment 5).

An-8  Cross-category spillover measured directly: export orders (and categories) in weapon categories in which the
      country has not obtained a tier-1 licence, regressed on its licence stock (PPML, country and year FE)
      -> tab_spillover_nonlicensed.csv
An-9  Event study (Table A2): joint Wald tests of the pre- and post-licence coefficients; numbers of never-licensed
      controls; countries, country-years and first-licence cohorts in each event-time bin
      -> tab_es_pretest.csv, tab_es_bins.csv
Run after analysis_maddison.py (uses panel_country_year.csv, ext_panel.csv, deals_clean.csv).
"""
import gc
import warnings
import numpy as np
import pandas as pd
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy.stats import chi2

warnings.filterwarnings("ignore")
END = 2025
ext = pd.read_csv("ext_panel.csv")
ext_l = ext[['lineage', 'year', 'log_milex', 'log_gdp_m', 'log_gdppc_m']].rename(columns={'lineage': 'country'})
ext_l['year'] = ext_l.year + 1
EXTM = ['log_gdp_m', 'log_gdppc_m', 'log_milex']
cy = pd.read_csv("panel_country_year.csv").drop(columns=['log_milex', 'log_gdp', 'log_gdppc'], errors='ignore')
cy = cy.merge(ext_l, on=['country', 'year'], how='left')

deals = pd.read_csv("deals_clean.csv")
st = deals[deals.recipient_type == 'state']
ex = deals[deals.supplier_type == 'state'][['supplier_lineage', 'order_year', 'category']].rename(columns={'supplier_lineage': 'country', 'order_year': 'year'})
lic = st[st.lic_L1 == 1].groupby(['recipient_lineage', 'category']).order_year.min().rename('first_lic_cat').reset_index() \
    .rename(columns={'recipient_lineage': 'country'})
ex = ex.merge(lic, on=['country', 'category'], how='left')
ex['never_lic'] = ex.first_lic_cat.isna()                              # category never licensed by this country (1950-2025)
ex['not_yet_lic'] = ex.first_lic_cat.isna() | (ex.first_lic_cat > ex.year)   # not licensed by the year of the export order
agg = ex.groupby(['country', 'year']).agg(
    exp_deals_neverlic=('never_lic', 'sum'), exp_deals_notyetlic=('not_yet_lic', 'sum'),
    exp_cats_neverlic=('category', lambda s: s[ex.loc[s.index, 'never_lic']].nunique()),
    exp_cats_notyetlic=('category', lambda s: s[ex.loc[s.index, 'not_yet_lic']].nunique())).reset_index()
cy = cy.merge(agg, on=['country', 'year'], how='left')
for c in ['exp_deals_neverlic', 'exp_deals_notyetlic', 'exp_cats_neverlic', 'exp_cats_notyetlic']:
    cy[c] = cy[c].fillna(0)
assert (cy.exp_deals_neverlic <= cy.exp_deals).all() and (cy.exp_deals_notyetlic <= cy.exp_deals).all()


def ppml(f, data):
    return smf.glm(f, data=data, family=sm.families.Poisson()).fit(cov_type='cluster', cov_kwds={'groups': data.country})


# ================================================================ An-8
print("An-8 spillover to never-licensed categories")
rows = []
S2 = cy.dropna(subset=EXTM)
RHS_FE = "log_imp_stock_l5 + C(country) + C(year)"
RHS_EXT = "log_imp_stock_l5 + log_gdp_m + log_gdppc_m + log_milex + C(country) + C(year)"
specs = [
    ('Table 3 (B1): all export orders, FE only', 'exp_deals', 'log_lic_stock_l5', RHS_FE, cy, 0.022),
    ('Table 3 (B2): all export orders, external controls', 'exp_deals', 'log_lic_stock_l5', RHS_EXT, S2, -0.117),
]
for out_lab, y in [('orders in never-licensed categories', 'exp_deals_neverlic'), ('orders in categories not yet licensed', 'exp_deals_notyetlic'),
                   ('number of never-licensed categories exported', 'exp_cats_neverlic')]:
    specs += [(f'{out_lab}, FE only', y, 'log_lic_stock_l5', RHS_FE, cy, None),
              (f'{out_lab}, external controls', y, 'log_lic_stock_l5', RHS_EXT, S2, None),
              (f'{out_lab}, any licence by t-5 (indicator), external controls', y, 'ever_lic_l5', RHS_EXT, S2, None)]
for lab, y, k, rhs, data, want in specs:
    m = ppml(f"{y} ~ {k} + {rhs}", data)
    b, se, p = m.params[k], m.bse[k], m.pvalues[k]
    if want is not None:
        assert round(b, 3) == want, (lab, b)
    pos = data.groupby('country')[y].sum() > 0
    note = ('mechanical: categories leave this outcome as they are licensed, so the coefficient is biased downward; not used'
            if y.endswith('notyetlic') else '')
    rows.append(dict(spec=lab, outcome=y, regressor=k, note=note, coef=b, se=se, lo=b - 1.96 * se, hi=b + 1.96 * se, p=p,
                     pct_effect=(np.exp(b) - 1) * 100, n=int(m.nobs), countries=data.country.nunique(),
                     countries_with_positive_outcome=int(pos.sum()), total_outcome=float(data[y].sum())))
    print(f"  {lab}: {b:.3f} (se {se:.3f}, p={p:.3f}) n={int(m.nobs)}", flush=True)
pd.DataFrame(rows).to_csv("tab_spillover_nonlicensed.csv", index=False)

# ================================================================ An-9
print("\nAn-9 event study")


def event_panel(sample, clip_lo):
    E = sample.copy()
    E = E[E.country.isin(E.groupby('country').exp_deals.sum().loc[lambda x: x > 0].index)]
    E['relb'] = E.rel.clip(clip_lo, 25)
    E['relb'] = np.where(E.first_lic.isna(), -999, (E.relb // 3) * 3).astype(int)
    E['relb_c'] = pd.Categorical(E.relb, categories=sorted(E.relb.unique()))
    return E


BIN = "C(relb_c, Treatment(reference=-3))"
designs = [('Maddison GDP, 1950-2025 (Table A2, Figure 1)', event_panel(cy.dropna(subset=EXTM), -12),
            f"exp_deals ~ {BIN} + log_imp_stock_l5 + log_gdp_m + log_gdppc_m + log_milex + C(country) + C(year)"),
           ('World Bank GDP, 1960-2025 (robustness)', event_panel(cy.merge(ext[['lineage', 'year', 'log_gdp', 'log_gdppc']].assign(year=lambda x: x.year + 1)
                                                                          .rename(columns={'lineage': 'country'}), on=['country', 'year'], how='left')
                                                                   .dropna(subset=['log_gdp', 'log_gdppc', 'log_milex']), -10),
            f"exp_deals ~ {BIN} + log_imp_stock_l5 + log_gdp + log_gdppc + log_milex + C(country) + C(year)")]
tests, bins = [], []
ref_a2 = pd.read_csv("tab_event_study_maddison.csv").set_index('rel')
for dlab, E, f in designs:
    me = ppml(f, E)
    names = {k: f"{BIN}[T.{k}]" for k in sorted(E.relb.unique()) if k not in (-3, -999)}
    if dlab.startswith('Maddison'):
        # same model as Table A2; the never-licensed bin is collinear with those countries' fixed effects, so the
        # design is rank-deficient and the identified bin coefficients agree only to numerical precision
        dmax = max(abs(me.params[nm] - ref_a2.loc[k, 'coef']) for k, nm in names.items())
        print(f"  max |difference| from Table A2 coefficients: {dmax:.2e}")
        assert dmax < 1e-3
    pre = [names[k] for k in names if k < -3]
    post = [names[k] for k in names if k >= 0]
    V = me.cov_params()
    for tlab, ks in [('pre-licence bins jointly zero (<=-10, -9 to -7, -6 to -4)', pre), ('post-licence bins jointly zero (0-2 ... >=24)', post),
                     ('post-licence bins 0-2 to 6-8 jointly zero (first decade)', [names[k] for k in names if 0 <= k <= 6]),
                     ('post-licence bins 9-11 ... >=24 jointly zero', [names[k] for k in names if k >= 9])]:
        b = me.params[ks].values; VV = V.loc[ks, ks].values
        w = float(b @ np.linalg.solve(VV, b))
        tests.append(dict(sample=dlab, test=tlab, chi2=w, df=len(ks), p=1 - chi2.cdf(w, len(ks)), n=int(me.nobs),
                          countries=E.country.nunique(), licensee_countries=E.loc[E.relb != -999, 'country'].nunique(),
                          never_licensed_countries=E.loc[E.relb == -999, 'country'].nunique()))
    # composition of each bin
    E['cohort'] = (E.first_lic // 10 * 10)
    ci = me.conf_int()
    for k in sorted(E.relb.unique()):
        g = E[E.relb == k]
        coh = g.drop_duplicates('country').cohort.value_counts().sort_index()
        bins.append(dict(sample=dlab, bin=('never-licensed controls' if k == -999 else ('<=-10' if k == -12 else ('>=24' if k == 24 else f'{k} to {k + 2}'))),
                         rel=k, coef=(0.0 if k in (-3, -999) else me.params[names[k]]),
                         lo=(np.nan if k in (-3, -999) else ci.loc[names[k], 0]), hi=(np.nan if k in (-3, -999) else ci.loc[names[k], 1]),
                         countries=g.country.nunique(), country_years=len(g), export_orders=int(g.exp_deals.sum()),
                         first_licence_cohorts='; '.join(f"{int(c)}s: {n}" for c, n in coh.items()) if k != -999 else '',
                         first_licence_years=(f"{int(g.first_lic.min())}-{int(g.first_lic.max())}" if k != -999 else '')))
    print(f"  {dlab}: n={int(me.nobs)}, countries={E.country.nunique()}", flush=True)
    del me; gc.collect()
tests = pd.DataFrame(tests); tests.to_csv("tab_es_pretest.csv", index=False)
bins = pd.DataFrame(bins); bins.to_csv("tab_es_bins.csv", index=False)
print(tests.round(3).to_string(index=False))
print(bins[bins['sample'].str.startswith('Maddison')].drop(columns='sample').round(2).to_string(index=False))
print(pd.DataFrame(rows)[['spec', 'coef', 'se', 'p', 'n', 'countries_with_positive_outcome']].round(3).to_string(index=False))
