"""Read the Kaggle M5 files and build a frozen, stratified subset."""
from pathlib import Path

import numpy as np
import pandas as pd

from .data import to_wide


FILES = ('sales_train_evaluation.csv', 'calendar.csv', 'sell_prices.csv')
FIRST_DATE = pd.Timestamp('2011-01-29')
LAST_SALES_DATE = pd.Timestamp('2016-05-22')
LAST_CALENDAR_DATE = pd.Timestamp('2016-06-19')
SALES_DAYS = tuple(f'd_{day}' for day in range(1, 1942))
IDS = ['store_id', 'item_id', 'cat_id']
CATEGORIES = {'FOODS', 'HOBBIES', 'HOUSEHOLD'}


def _allocate_subset(candidates, count, rng):
    # Choose one store per product before stratifying, so each sampled series
    # gets a distinct item ID and store/item relationships remain unambiguous.
    candidates = candidates.iloc[rng.permutation(len(candidates))]
    candidates = candidates.drop_duplicates('item_id')
    if len(candidates) < count:
        raise ValueError(f'Chỉ có {len(candidates)} mặt hàng đủ điều kiện, cần {count}.')
    candidates = candidates.sort_values(['cat_id', 'pretrain_mean', 'item_id']).copy()
    categories = candidates.groupby('cat_id', sort=True)
    if set(categories.groups) != CATEGORIES:
        raise ValueError('Cần đủ FOODS, HOBBIES và HOUSEHOLD trong tập đủ điều kiện.')
    candidates['volume_band'] = (
        categories.cumcount() * 3 // categories['item_id'].transform('size')
    )
    strata = candidates.groupby(['cat_id', 'volume_band'], sort=True)
    exact = strata.size() * count / len(candidates)
    quota = np.floor(exact).astype(int)
    remainder = (exact - quota).sort_values(ascending=False, kind='stable')
    quota.loc[remainder.index[:count - int(quota.sum())]] += 1
    rows = [rng.choice(group.index.to_numpy(), size=int(quota.loc[key]), replace=False)
            for key, group in strata]
    return candidates.loc[np.concatenate(rows)].sort_values(['store_id', 'item_id']).copy()


def load_m5(data_dir, first_training_origin, *, count=500, seed=42):
    """Return (wide sales, series mapping) in the project store/item order."""
    sales_path, calendar_path, prices_path = (Path(data_dir) / name for name in FILES)
    calendar = pd.read_csv(calendar_path, usecols=['date', 'd', 'wm_yr_wk'])
    calendar['date'] = pd.to_datetime(calendar['date'], format='%Y-%m-%d', errors='raise')
    expected = pd.date_range(FIRST_DATE, LAST_CALENDAR_DATE, name='date')
    day_codes = [f'd_{day}' for day in range(1, len(expected) + 1)]
    calendar = calendar.sort_values('date').set_index('date')
    if (not calendar.index.equals(expected) or calendar['d'].tolist() != day_codes
            or calendar['wm_yr_wk'].isna().any()):
        raise ValueError('calendar.csv phải ánh xạ liên tục d_1–d_1969 tới ngày M5.')
    if calendar.loc[LAST_SALES_DATE, 'd'] != SALES_DAYS[-1]:
        raise ValueError('Ngày cuối có nhãn bán hàng không khớp lịch M5.')

    header = pd.read_csv(sales_path, nrows=0).columns
    if set(c for c in header if c.startswith('d_')) != set(SALES_DAYS):
        raise ValueError('sales_train_evaluation.csv cần đúng các cột d_1–d_1941.')
    cutoff = pd.Timestamp(first_training_origin)
    sales_calendar = calendar.loc[:LAST_SALES_DATE]
    pretrain_days = sales_calendar.loc[sales_calendar.index < cutoff, 'd'].tolist()
    if not 392 <= len(pretrain_days) < len(SALES_DAYS):
        raise ValueError('Mốc huấn luyện cần ít nhất 392 ngày và phải nằm trong lịch sales.')

    first_week = calendar.iloc[0]['wm_yr_wk']
    opening_prices = []
    for chunk in pd.read_csv(prices_path, usecols=['store_id', 'item_id', 'wm_yr_wk', 'sell_price'],
                             chunksize=250_000):
        opening_prices.append(chunk.loc[chunk['wm_yr_wk'].eq(first_week),
                                        ['store_id', 'item_id', 'sell_price']])
    opening = pd.concat(opening_prices, ignore_index=True)
    if opening.duplicated(['store_id', 'item_id']).any():
        raise ValueError('Trùng giá tuần đầu cho cùng cửa hàng–mặt hàng.')
    price = pd.to_numeric(opening['sell_price'], errors='raise')
    opening = opening.loc[np.isfinite(price) & price.gt(0)]

    sales = pd.read_csv(sales_path, usecols=IDS + pretrain_days)
    if sales.duplicated(['store_id', 'item_id']).any() or sales[IDS].isna().any().any():
        raise ValueError('Khóa cửa hàng–mặt hàng không đầy đủ hoặc bị trùng.')
    stores = {key: index for index, key in enumerate(sorted(sales['store_id'].unique()), 1)}
    if len(stores) != 10 or set(sales['cat_id']) != CATEGORIES:
        raise ValueError('Dữ liệu M5 cần 10 cửa hàng và đủ ba danh mục.')
    sales['pretrain_mean'] = sales[pretrain_days].mean(axis=1)
    candidates = sales[IDS + ['pretrain_mean']].join(
        opening.set_index(['store_id', 'item_id'])['sell_price'],
        on=['store_id', 'item_id'], how='inner',
    ).sort_values(['store_id', 'item_id'])
    selected = _allocate_subset(candidates, count, np.random.default_rng(seed))
    del sales

    # Read the full timeline only for selected raw row numbers. row 0 is the CSV header.
    row_numbers = set(selected.index + 1)
    series = pd.read_csv(sales_path, usecols=IDS + list(SALES_DAYS),
                         skiprows=lambda row: row != 0 and row not in row_numbers)
    series = selected[IDS + ['pretrain_mean', 'volume_band']].merge(
        series, on=IDS, how='left', validate='one_to_one', sort=False)
    item_ids = {key: index for index, key in enumerate(sorted(series['item_id']), 1)}
    series['store'] = series['store_id'].map(stores)
    series['item'] = series['item_id'].map(item_ids)
    values = series[list(SALES_DAYS)].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any() or (values % 1 != 0).any():
        raise ValueError('Sales của các chuỗi đã chọn phải là số nguyên hữu hạn, không âm.')
    long = pd.DataFrame({
        'date': np.repeat(sales_calendar.index.to_numpy(), len(series)),
        'store': np.tile(series['store'].to_numpy(), len(SALES_DAYS)),
        'item': np.tile(series['item'].to_numpy(), len(SALES_DAYS)),
        'sales': values.T.reshape(-1).astype('int64'),
    })
    mapping = series[['store', 'item'] + IDS + ['pretrain_mean', 'volume_band']]
    return to_wide(long).sort_index(axis=1), mapping.sort_values(['store', 'item']).reset_index(drop=True)
