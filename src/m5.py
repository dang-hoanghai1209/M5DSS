"""Read the Kaggle M5 files and build or replay a frozen subset."""
from dataclasses import dataclass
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
CALENDAR_COLUMNS = (
    'date', 'd', 'wm_yr_wk', 'event_name_1', 'event_type_1',
    'event_name_2', 'event_type_2', 'snap_CA', 'snap_TX', 'snap_WI',
)
PRICE_EVENT_FEATURES = (
    'planned_sell_price', 'price_ratio_28', 'target_price_missing',
    'event_count', 'event_cultural', 'event_national',
    'event_religious', 'event_sporting', 'snap',
)


def _calendar(data_dir):
    calendar = pd.read_csv(Path(data_dir) / FILES[1], usecols=CALENDAR_COLUMNS)
    calendar['date'] = pd.to_datetime(calendar['date'], format='%Y-%m-%d', errors='raise')
    expected = pd.date_range(FIRST_DATE, LAST_CALENDAR_DATE, name='date')
    day_codes = [f'd_{day}' for day in range(1, len(expected) + 1)]
    calendar = calendar.sort_values('date').set_index('date')
    if (not calendar.index.equals(expected) or calendar['d'].tolist() != day_codes
            or calendar['wm_yr_wk'].isna().any()):
        raise ValueError('calendar.csv must map continuous d_1-d_1969 to M5 dates.')
    if calendar.loc[LAST_SALES_DATE, 'd'] != SALES_DAYS[-1]:
        raise ValueError('Last labelled sales date does not match the M5 calendar.')
    return calendar


def _validate_mapping(mapping):
    required = ['store', 'item'] + IDS
    if not set(required).issubset(mapping.columns):
        raise ValueError(f'Frozen mapping requires columns {required}.')
    out = mapping.copy()
    for name in ('store', 'item'):
        out[name] = pd.to_numeric(out[name], errors='raise')
    if ((out[['store', 'item']] % 1) != 0).any().any() or (out[['store', 'item']] < 1).any().any():
        raise ValueError('Internal store/item identifiers must be positive integers.')
    out[['store', 'item']] = out[['store', 'item']].astype(int)
    if (out.duplicated(['store', 'item']).any()
            or out.duplicated(['store_id', 'item_id']).any()
            or out[required].isna().any().any()):
        raise ValueError('Frozen mapping has missing or duplicate series keys.')
    pairs = list(map(tuple, out[['store', 'item']].to_numpy()))
    if pairs != sorted(pairs):
        raise ValueError('Frozen mapping must be ordered by internal store/item.')
    return out


def load_m5_frozen(data_dir, mapping):
    """Load sales in exactly the order of a previously locked mapping."""
    data_dir = Path(data_dir)
    mapping = _validate_mapping(mapping)
    sales_path = data_dir / FILES[0]
    header = pd.read_csv(sales_path, nrows=0).columns
    if set(c for c in header if c.startswith('d_')) != set(SALES_DAYS):
        raise ValueError('sales_train_evaluation.csv must contain exactly d_1-d_1941.')
    ids = pd.read_csv(sales_path, usecols=IDS)
    if ids.duplicated(['store_id', 'item_id']).any():
        raise ValueError('Duplicate raw store/item key in M5 sales.')
    ids['_csv_row'] = np.arange(1, len(ids) + 1)
    selected = mapping.merge(ids, on=IDS, how='left', validate='one_to_one', sort=False)
    if selected['_csv_row'].isna().any():
        raise ValueError('Frozen mapping contains a series absent from the sales CSV.')
    row_numbers = set(selected['_csv_row'].astype(int))
    series = pd.read_csv(
        sales_path, usecols=IDS + list(SALES_DAYS),
        skiprows=lambda row: row != 0 and row not in row_numbers,
    )
    required = ['store', 'item'] + IDS
    series = mapping[required].merge(
        series, on=IDS, how='left', validate='one_to_one', sort=False,
    )
    if series[list(SALES_DAYS)].isna().any().any():
        raise ValueError('Frozen sales rows are incomplete.')
    values = series[list(SALES_DAYS)].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any() or (values % 1 != 0).any():
        raise ValueError('Frozen sales values must be finite non-negative integers.')
    calendar = _calendar(data_dir).loc[:LAST_SALES_DATE]
    long = pd.DataFrame({
        'date': np.repeat(calendar.index.to_numpy(), len(series)),
        'store': np.tile(series['store'].to_numpy(), len(SALES_DAYS)),
        'item': np.tile(series['item'].to_numpy(), len(SALES_DAYS)),
        'sales': values.T.reshape(-1).astype('int64'),
    })
    wide = to_wide(long).reindex(columns=pd.MultiIndex.from_frame(mapping[['store', 'item']]))
    if list(wide.columns) != list(map(tuple, mapping[['store', 'item']].to_numpy())):
        raise AssertionError('Frozen series order changed while pivoting sales.')
    return wide


@dataclass
class M5Covariates:
    """Daily planned price and calendar features for the frozen series order.

    Missing weekly prices are carried forward only. No later price is ever
    back-filled. The target price is treated as a pre-announced plan; its
    28-day ratio denominator is restricted to dates strictly before origin.
    """
    calendar: pd.DataFrame
    raw_daily_price: pd.DataFrame
    filled_daily_price: pd.DataFrame
    states: tuple[str, ...]

    @property
    def pairs(self):
        return list(self.filled_daily_price.columns)

    def feature_matrix(self, origin, horizon=30):
        origin = pd.Timestamp(origin).normalize()
        if not 1 <= horizon <= 30:
            raise ValueError('M5 exogenous horizon must be in 1-30.')
        history_dates = pd.date_range(origin - pd.Timedelta(days=28), origin - pd.Timedelta(days=1))
        target_dates = pd.date_range(origin, periods=horizon)
        if (not history_dates.isin(self.calendar.index).all()
                or not target_dates.isin(self.calendar.index).all()):
            raise ValueError('Price/event window falls outside the M5 calendar.')
        denominator = self.filled_daily_price.loc[history_dates].mean().to_numpy(float)
        if not np.isfinite(denominator).all() or (denominator <= 0).any():
            raise ValueError('Every series needs a positive 28-day pre-origin price denominator.')
        rows = []
        for day in target_dates:
            planned = self.filled_daily_price.loc[day].to_numpy(float)
            missing = self.raw_daily_price.loc[day].isna().to_numpy(float)
            cal = self.calendar.loc[day]
            event_types = {str(cal[name]).lower() for name in ('event_type_1', 'event_type_2')
                           if pd.notna(cal[name])}
            event_count = int(pd.notna(cal['event_name_1'])) + int(pd.notna(cal['event_name_2']))
            snap = np.array([float(cal[f'snap_{state}']) for state in self.states])
            n = len(planned)
            rows.append(np.column_stack([
                planned,
                planned / denominator,
                missing,
                np.full(n, event_count),
                np.full(n, int('cultural' in event_types)),
                np.full(n, int('national' in event_types)),
                np.full(n, int('religious' in event_types)),
                np.full(n, int('sporting' in event_types)),
                snap,
            ]))
        matrix = np.vstack(rows).astype('float32')
        if matrix.shape != (horizon * len(self.pairs), len(PRICE_EVENT_FEATURES)):
            raise AssertionError('Unexpected M5 price/event feature shape.')
        if not np.isfinite(matrix).all():
            raise ValueError('M5 price/event features must be finite.')
        return matrix

    def audit(self, origins, horizon=30):
        rows = []
        for origin in pd.to_datetime(origins):
            target = pd.date_range(origin, periods=horizon)
            rows.append({
                'origin': str(origin.date()),
                'denominator_start': str((origin - pd.Timedelta(days=28)).date()),
                'denominator_end': str((origin - pd.Timedelta(days=1)).date()),
                'target_end': str(target[-1].date()),
                'target_price_missing_cells': int(self.raw_daily_price.loc[target].isna().sum().sum()),
                'target_cells': int(horizon * len(self.pairs)),
            })
        return pd.DataFrame(rows)


def load_m5_covariates(data_dir, mapping):
    """Load price, event and state-SNAP features for a frozen mapping."""
    data_dir = Path(data_dir)
    mapping = _validate_mapping(mapping)
    calendar = _calendar(data_dir)
    keys = mapping[['store_id', 'item_id', 'store', 'item']]
    selected_prices = []
    for chunk in pd.read_csv(
            data_dir / FILES[2],
            usecols=['store_id', 'item_id', 'wm_yr_wk', 'sell_price'],
            chunksize=250_000):
        selected_prices.append(chunk.merge(
            keys, on=['store_id', 'item_id'], how='inner', validate='many_to_one', sort=False,
        ))
    prices = pd.concat(selected_prices, ignore_index=True)
    if prices.duplicated(['store', 'item', 'wm_yr_wk']).any():
        raise ValueError('Duplicate weekly price for a frozen series.')
    prices['sell_price'] = pd.to_numeric(prices['sell_price'], errors='raise')
    if not np.isfinite(prices['sell_price']).all() or (prices['sell_price'] <= 0).any():
        raise ValueError('Observed M5 prices must be finite and positive.')
    pairs = pd.MultiIndex.from_frame(mapping[['store', 'item']])
    weekly = prices.pivot(index='wm_yr_wk', columns=['store', 'item'], values='sell_price')
    weekly = weekly.reindex(columns=pairs)
    raw_daily = weekly.reindex(calendar['wm_yr_wk'].to_numpy())
    raw_daily.index = calendar.index
    filled_daily = raw_daily.ffill()
    if filled_daily.isna().any().any():
        raise ValueError('A frozen series lacks a price at or before its first calendar date.')
    states = tuple(str(value).split('_', 1)[0] for value in mapping['store_id'])
    if not set(states).issubset({'CA', 'TX', 'WI'}):
        raise ValueError('M5 SNAP state must be CA, TX or WI.')
    return M5Covariates(calendar, raw_daily, filled_daily, states)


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
