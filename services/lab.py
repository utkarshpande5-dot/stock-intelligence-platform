"""Independent research. Only this module imports the estimator."""

import numpy as np
from sklearn.tree import DecisionTreeRegressor
from services.portfolio import BUY, SELL, SLIP


def explain(tree, leaf, features):
    def visit(node, path):
        if node == leaf:
            return path
        if tree.children_left[node] < 0:
            return None
        name = features[tree.feature[node]]
        value = tree.threshold[node]
        return visit(
            tree.children_left[node], path + [f"{name} ≤ {value:.3f}%"]
        ) or visit(tree.children_right[node], path + [f"{name} > {value:.3f}%"])

    return visit(0, []) or []


def research(days, close, opens, base, flags, atr):
    # Use observations ten sessions apart. The calendar split is fixed before fitting.
    # Only targets that finish strictly before the first test signal enter training.
    split = len(days) - 121
    features = {
        "5-day return": close.pct_change(5, fill_method=None),
        "20-day return": close.pct_change(20, fill_method=None),
        "63-day return": close.pct_change(63, fill_method=None),
        "Distance from 50-day average": close / close.rolling(50).mean() - 1,
        "ATR as a share of close": atr,
    }
    dates = []
    samples = []
    outcomes = []
    for t in range(len(days) - 11, max(125, len(days) - 510), -10):
        if t < split <= t + 10:
            continue
        x = np.column_stack([100 * f.iloc[t].values for f in features.values()])
        with np.errstate(divide="ignore", invalid="ignore"):
            y = (
                close.iloc[t + 10].values
                * (1 - SLIP)
                * (1 - SELL)
                / (opens[t + 1] * (1 + SLIP) * (1 + BUY))
                - 1
                - 15.93 / 25000
            )
        ok = base[t] & np.isfinite(x).all(1) & np.isfinite(y) & (opens[t + 1] > 0)
        ok &= (
            ~flags[t + 1 : t + 11].any(0) & close.iloc[t : t + 11].notna().all(0).values
        )
        dates.extend([t] * int(ok.sum()))
        samples.append(x[ok])
        outcomes.append(y[ok])
    if not dates:
        return dict(error="Waiting for more history.")
    times = np.array(dates)
    x = np.concatenate(samples)
    y = np.concatenate(outcomes)
    train = times < split
    test = ~train
    if train.sum() < 500 or test.sum() < 100:
        return dict(error="Too few complete training or test observations.")
    model = DecisionTreeRegressor(
        max_depth=3, min_samples_leaf=max(100, int(0.05 * train.sum())), random_state=40
    )
    model.fit(x[train], y[train])
    leaves = model.apply(x)
    best = max(
        np.unique(leaves[train]), key=lambda k: float(y[train & (leaves == k)].mean())
    )
    chosen = leaves == best
    holdout = test & chosen
    first = holdout & (times < split + 60)
    second = holdout & ~first

    def stats(mask):
        return dict(
            trades=int(mask.sum()),
            dates=int(len(np.unique(times[mask]))),
            mean=float(y[mask].mean()) if mask.any() else None,
            wins=float((y[mask] > 0).mean()) if mask.any() else None,
        )

    return dict(
        conditions=explain(model.tree_, best, list(features)),
        train_end=days[max(times[train]) + 10].date().isoformat(),
        test_start=days[min(times[test])].date().isoformat(),
        test_end=days[-1].date().isoformat(),
        train=stats(train & chosen),
        test=stats(holdout),
        all=stats(test),
        early=stats(first),
        late=stats(second),
    )
