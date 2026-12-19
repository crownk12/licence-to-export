"""An-6 (referee A, comment 4): does the recording of licensed production in SIPRI's comments vary across
suppliers, weapon categories and periods?  Shares of state-recipient orders coded tier 1 and tiers 1-3, together
with indicators of how fully SIPRI annotates records (any comment; tier-1 codes qualified as 'probably/possibly').
Output: tab_lic_coverage.csv
"""
import numpy as np
import pandas as pd

WEST_EU = {'United Kingdom', 'France', 'Germany', 'Italy', 'Netherlands', 'Sweden', 'Switzerland', 'Spain', 'Belgium',
           'Austria', 'Norway', 'Denmark', 'Finland', 'Czechia', 'Poland'}
d = pd.read_csv("deals_clean.csv")
st = d[d.recipient_type == 'state'].copy()
st['supplier_bloc'] = np.where(st.supplier_type != 'state', 'Unidentified or non-state supplier',
                      np.where(st.supplier_lineage == 'United States', 'United States',
                      np.where(st.supplier_lineage == 'Russia', 'USSR/Russia',
                      np.where(st.supplier_lineage.isin(WEST_EU), 'Western Europe', 'Other suppliers'))))
st['decade'] = (st.order_year.clip(lower=1950) // 10 * 10).astype(int).astype(str) + 's'
st['has_comment'] = (st.comments.fillna('').str.strip() != '').astype(int)
st['comment_words'] = st.comments.fillna('').str.split().str.len()


def summarise(g):
    t1 = g.lic_L1 == 1
    return pd.Series({'orders': len(g), 'tier1_orders': int(t1.sum()), 'tier1_share_pct': t1.mean() * 100,
                      'tier1to3_orders': int(g.lic_any.sum()), 'tier1to3_share_pct': g.lic_any.mean() * 100,
                      'orders_with_comment_pct': g.has_comment.mean() * 100, 'mean_comment_words': g.comment_words.mean(),
                      'tier1_qualified_probably_possibly_pct': (g.loc[t1, 'lic_uncertain'].mean() * 100) if t1.any() else np.nan,
                      'tier1_partial_order_pct': (g.loc[t1, 'lic_partial'].mean() * 100) if t1.any() else np.nan})


out = []
for dim, cols in [('All state-recipient orders', None), ('Supplier bloc', ['supplier_bloc']), ('Weapon category', ['category']),
                  ('Decade of order', ['decade']), ('Supplier bloc x decade', ['supplier_bloc', 'decade'])]:
    if cols is None:
        r = summarise(st).to_frame().T; r.insert(0, 'level', 'all')
    else:
        r = st.groupby(cols).apply(summarise).reset_index()
        r.insert(0, 'level', r[cols].astype(str).agg(' | '.join, axis=1)); r = r.drop(columns=cols)
    r.insert(0, 'dimension', dim)
    out.append(r)
out = pd.concat(out, ignore_index=True)
out.to_csv("tab_lic_coverage.csv", index=False)
pd.set_option('display.width', 250)
print(out[out.dimension != 'Supplier bloc x decade'].round(1).to_string(index=False))
