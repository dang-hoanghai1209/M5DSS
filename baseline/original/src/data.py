"""Đọc dữ liệu và kiểm tra khóa."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

def load_sales(path=None):
    frame = pd.read_csv(path or ROOT / 'data/train.csv')
    required = {'date','store','item','sales'}
    if not required.issubset(frame.columns):
        raise ValueError('CSV cần date, store, item, sales.')
    frame['date']=pd.to_datetime(frame['date'],errors='coerce')
    for name in ['store','item','sales']:frame[name]=pd.to_numeric(frame[name],errors='coerce')
    if not np.isfinite(frame[['store','item','sales']].to_numpy()).all():raise ValueError('Mã hoặc lượng bán không hữu hạn.')
    if (frame[['store','item']]%1!=0).any().any() or (frame[['store','item']]<1).any().any():raise ValueError('Mã phải là số nguyên dương.')
    if frame[list(required)].isna().any().any():
        raise ValueError('Có giá trị trống hoặc ngày không hợp lệ.')
    if frame.duplicated(['date','store','item']).any():
        raise ValueError('Trùng khóa ngày–cửa hàng–mặt hàng.')
    if (frame.sales < 0).any() or (frame.sales % 1 != 0).any():
        raise ValueError('Lượng bán phải là số nguyên không âm.')
    return frame.sort_values(['date','store','item']).reset_index(drop=True)

def to_wide(frame):
    wide = frame.pivot(index='date', columns=['store','item'], values='sales').sort_index()
    expected = pd.date_range(wide.index.min(), wide.index.max())
    if wide.isna().any().any() or not wide.index.equals(expected):
        raise ValueError('Có ngày hoặc cặp cửa hàng–mặt hàng bị thiếu.')
    return wide

def validate_inventory(frame, pairs):
    required=['store','item','on_hand']
    if not set(required).issubset(frame):
        raise ValueError('Tồn kho cần ba cột store, item, on_hand.')
    out=frame[required].copy()
    for name in required:
        out[name]=pd.to_numeric(out[name],errors='coerce')
    if out.isna().any().any() or not np.isfinite(out.to_numpy()).all():
        raise ValueError('Tồn kho có ô trống hoặc không phải số hữu hạn.')
    if (out.to_numpy()%1 != 0).any() or (out.on_hand<0).any():
        raise ValueError('Mã và tồn phải là số nguyên; tồn không âm.')
    out=out.astype(int)
    if out.duplicated(['store','item']).any():
        raise ValueError('Trùng cặp cửa hàng–mặt hàng.')
    valid=set(pairs)
    if any(tuple(x) not in valid for x in out[['store','item']].to_numpy()):
        raise ValueError('Mã cửa hàng/mặt hàng không có trong lịch sử.')
    return out

def csv_bytes(frame):
    # UTF-8 BOM giúp Excel Windows đọc tiếng Việt.
    return frame.to_csv(index=False).encode('utf-8-sig')
