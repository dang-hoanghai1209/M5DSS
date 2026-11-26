"""SQLite cục bộ: snapshot theo ngày, đơn chờ, đề xuất và nhật ký."""
from pathlib import Path
import sqlite3,json,uuid
from datetime import datetime,timezone
from contextlib import contextmanager
import numpy as np
import pandas as pd
from .data import ROOT,validate_inventory

class Repository:
    def __init__(self,path=None):
        self.path=Path(path or ROOT/'runtime/app.sqlite')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS snapshot(as_of TEXT,store INTEGER,item INTEGER,on_hand INTEGER,
              PRIMARY KEY(as_of,store,item));
            CREATE TABLE IF NOT EXISTS revision(as_of TEXT PRIMARY KEY,value INTEGER);
            CREATE TABLE IF NOT EXISTS orders(order_id TEXT PRIMARY KEY,as_of TEXT,store INTEGER,item INTEGER,
              qty INTEGER,expected_at TEXT,status TEXT,run_id TEXT);
            CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY,as_of TEXT,revision INTEGER,
              params TEXT,rows_json TEXT,status TEXT,created_at TEXT);
            CREATE TABLE IF NOT EXISTS budget_ledger(run_id TEXT PRIMARY KEY,as_of TEXT,
              amount REAL NOT NULL,actor TEXT NOT NULL,note TEXT NOT NULL,created_at TEXT);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,created_at TEXT,action TEXT,detail TEXT);
            """)
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=15)
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    @staticmethod
    def _number(value,name,positive=False,integer=False):
        try:v=float(value)
        except (ValueError,TypeError,OverflowError):raise ValueError(f'{name} không hợp lệ.')
        if isinstance(value,(bool,np.bool_)) or not np.isfinite(v) or v<0 or (positive and v<=0) or (integer and (v%1 or v>2**53-1)):
            raise ValueError(f'{name} không hợp lệ.')
        return int(v) if integer else v

    def _validate_run(self,c,day,params,rows):
        total=self._number(params.get('budget_total',params.get('budget',0)),'Ngân sách')
        fee=self._number(params.get('fee',20000),'Phí')
        valid_pairs=set(c.execute('SELECT store,item FROM snapshot WHERE as_of=?',(day,)).fetchall())
        if not valid_pairs:raise ValueError('Snapshot không tồn tại.')
        items=[];seen=set();amount=0.
        for raw in rows:
            try:
                key=(self._number(raw['store'],'Cửa hàng',True,True),self._number(raw['item'],'Mặt hàng',True,True))
                qty=self._number(raw['quantity'],'Số lượng',integer=True)
                price=self._number(raw['unit_cost'],'Giá',positive=True)
                eta=pd.Timestamp(raw['expected_at'])
            except (KeyError,TypeError,OverflowError) as e:raise ValueError('Draft thiếu trường hợp lệ.') from e
            if key not in valid_pairs or key in seen:raise ValueError('Cặp hàng không hợp lệ hoặc trùng.')
            if pd.isna(eta) or eta.tzinfo is not None or eta.normalize()<pd.Timestamp(day):raise ValueError('ETA không hợp lệ.')
            seen.add(key)
            if 'capacity' in raw and qty>self._number(raw['capacity'],'Capacity',integer=True):raise ValueError('Vượt capacity.')
            if 'requested' in raw and qty>self._number(raw['requested'],'Requested',integer=True):raise ValueError('Vượt requested.')
            item=dict(raw,store=key[0],item=key[1],quantity=qty,unit_cost=price,expected_at=eta.strftime('%Y-%m-%d'))
            items.append(item)
            if qty:amount+=qty*price+fee
        if not np.isfinite(amount):raise ValueError('Chi phí không hữu hạn.')
        return items,amount,total
    def audit(self,c,action,detail):
        c.execute('INSERT INTO audit(created_at,action,detail) VALUES(?,?,?)',
                  (datetime.now(timezone.utc).isoformat(),action,json.dumps(detail,ensure_ascii=False)))
    def rev(self,origin):
        with self.connect() as c:
            r=c.execute('SELECT value FROM revision WHERE as_of=?',(str(origin)[:10],)).fetchone()
        return r[0] if r else 0
    def seed(self,wide,origin):
        day=str(origin)[:10]
        with self.connect() as c:
            if c.execute('SELECT 1 FROM revision WHERE as_of=?',(day,)).fetchone():return
            mean=wide.loc[wide.index<pd.Timestamp(origin)].iloc[-28:].mean().to_numpy()
            rows=[]
            for j,(store,item) in enumerate(wide.columns):
                days=[2,5,9,14,20][j%5];stock=int(np.ceil(mean[j]*days))
                rows.append((day,int(store),int(item),stock))
                if j%11==0:
                    c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)',
                        (uuid.uuid4().hex,day,int(store),int(item),int(np.ceil(mean[j]*4)),
                        (pd.Timestamp(origin)+pd.Timedelta(days=3 if j%2 else 10)).strftime('%Y-%m-%d'),'open','demo'))
            c.executemany('INSERT INTO snapshot VALUES(?,?,?,?)',rows)
            c.execute('INSERT INTO revision VALUES(?,1)',(day,))
            self.audit(c,'create_demo',{'as_of':day})
    def inventory(self,origin):
        with self.connect() as c:
            return pd.read_sql_query('SELECT store,item,on_hand FROM snapshot WHERE as_of=? ORDER BY store,item',
                                     c,params=(str(origin)[:10],))
    def orders(self,origin):
        with self.connect() as c:
            return pd.read_sql_query('SELECT * FROM orders WHERE as_of=? ORDER BY expected_at,store,item',
                                     c,params=(str(origin)[:10],))
    def update_inventory(self,origin,frame,pairs,expected_rev):
        valid=validate_inventory(frame,pairs);day=str(origin)[:10]
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            current=c.execute('SELECT value FROM revision WHERE as_of=?',(day,)).fetchone()
            if not current or current[0]!=expected_rev:raise ValueError('Dữ liệu đã thay đổi; tải lại trước khi lưu.')
            c.executemany('UPDATE snapshot SET on_hand=? WHERE as_of=? AND store=? AND item=?',
                          [(int(r.on_hand),day,int(r.store),int(r.item)) for r in valid.itertuples()])
            c.execute('UPDATE revision SET value=value+1 WHERE as_of=?',(day,))
            self.audit(c,'update_inventory',{'as_of':day,'rows':len(valid)})
    def add_order(self,origin,store,item,qty,expected_at,pairs,expected_rev):
        day=str(origin)[:10]
        if (store,item) not in pairs or qty<1 or int(qty)!=qty:raise ValueError('Mã hàng hoặc số lượng không hợp lệ.')
        date=pd.Timestamp(expected_at)
        if pd.isna(date):raise ValueError('Thiếu ngày nhận.')
        if date.normalize()<pd.Timestamp(day):raise ValueError('Ngày hàng về không được trước ngày đánh giá.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT value FROM revision WHERE as_of=?',(day,)).fetchone()[0]!=expected_rev:
                raise ValueError('Dữ liệu đã thay đổi; tải lại.')
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)',
                (uuid.uuid4().hex,day,int(store),int(item),int(qty),date.strftime('%Y-%m-%d'),'open','manual'))
            c.execute('UPDATE revision SET value=value+1 WHERE as_of=?',(day,))
            self.audit(c,'add_order',{'as_of':day,'qty':int(qty)})
    def receive(self,origin,order_id):
        day=str(origin)[:10]
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT store,item,qty,expected_at,status FROM orders WHERE as_of=? AND order_id=?',
                          (day,order_id)).fetchone()
            if not row or row[4]!='open':raise ValueError('Đơn không còn chờ nhận.')
            if row[3]>day:raise ValueError('Chưa đến ngày nhận trong snapshot này.')
            c.execute('UPDATE snapshot SET on_hand=on_hand+? WHERE as_of=? AND store=? AND item=?',(row[2],day,row[0],row[1]))
            c.execute("UPDATE orders SET status='received' WHERE order_id=?",(order_id,))
            c.execute('UPDATE revision SET value=value+1 WHERE as_of=?',(day,))
            self.audit(c,'receive',{'order_id':order_id})
    def save_run(self,origin,revision,params,rows):
        run=uuid.uuid4().hex
        day=pd.Timestamp(origin).strftime('%Y-%m-%d')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            current=c.execute('SELECT value FROM revision WHERE as_of=?',(day,)).fetchone()
            if not current or current[0]!=revision:raise ValueError('Revision đã cũ.')
            self._validate_run(c,day,params,rows.to_dict('records'))
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?,?,?)',
                (run,day,revision,json.dumps(params,ensure_ascii=False,allow_nan=False),
                 rows.to_json(orient='records',force_ascii=False),'draft',datetime.now(timezone.utc).isoformat()))
            self.audit(c,'save_plan',{'run_id':run})
        return run
    def budget_spent(self,origin):
        with self.connect() as c:
            return float(c.execute('SELECT COALESCE(SUM(amount),0) FROM budget_ledger WHERE as_of=?',
                                   (str(origin)[:10],)).fetchone()[0])
    def approve(self,run_id,actor='Người quản lý demo',note='Xác nhận sau khi xem giải thích'):
        if not actor.strip() or not note.strip():raise ValueError('Cần tên người duyệt và lý do.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT as_of,revision,rows_json,status,params FROM runs WHERE run_id=?',(run_id,)).fetchone()
            if not row:raise ValueError('Không tìm thấy đề xuất.')
            day,rev,raw,status,params_raw=row
            if status!='draft':raise ValueError('Đề xuất đã được xác nhận.')
            if c.execute('SELECT value FROM revision WHERE as_of=?',(day,)).fetchone()[0]!=rev:
                raise ValueError('Đề xuất cũ do tồn/đơn chờ đã thay đổi. Hãy tính lại.')
            count=0
            params=json.loads(params_raw)
            items,amount,total=self._validate_run(c,day,params,json.loads(raw))
            spent=float(c.execute('SELECT COALESCE(SUM(amount),0) FROM budget_ledger WHERE as_of=?',(day,)).fetchone()[0])
            if not np.isfinite([total,amount]).all() or amount<0 or spent+amount>total+1e-6:
                raise ValueError('Ngân sách kỳ không đủ sau các lần duyệt. Hãy tính lại hoặc sửa hạn mức.')
            if amount<=0:raise ValueError('Không có dòng đặt hàng để duyệt.')
            c.execute('INSERT INTO budget_ledger VALUES(?,?,?,?,?,?)',
                      (run_id,day,amount,actor.strip(),note.strip(),datetime.now(timezone.utc).isoformat()))
            for item in items:
                if int(item['quantity'])<=0:continue
                c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)',
                    (uuid.uuid4().hex,day,int(item['store']),int(item['item']),int(item['quantity']),
                     item['expected_at'],'open',run_id));count+=1
            c.execute("UPDATE runs SET status='approved' WHERE run_id=?",(run_id,))
            c.execute('UPDATE revision SET value=value+1 WHERE as_of=?',(day,))
            self.audit(c,'approve_local_plan',{'run_id':run_id,'lines':count,'amount':amount,'actor':actor,'note':note})
        return count
    def reject(self,run_id,actor,note):
        if not actor.strip() or not note.strip():raise ValueError('Cần tên và lý do từ chối.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            changed=c.execute("UPDATE runs SET status='rejected' WHERE run_id=? AND status='draft'",(run_id,)).rowcount
            if changed!=1:raise ValueError('Phương án không còn ở trạng thái nháp.')
            self.audit(c,'reject',{'run_id':run_id,'actor':actor,'note':note})
    def reschedule(self,origin,order_id,expected_at,expected_rev,reason):
        day=str(origin)[:10];eta=pd.Timestamp(expected_at)
        if pd.isna(eta) or eta<pd.Timestamp(day) or not reason.strip():
            raise ValueError('Ngày nhận phải từ ngày đánh giá và cần lý do.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute('SELECT value FROM revision WHERE as_of=?',(day,)).fetchone()[0]!=expected_rev:
                raise ValueError('Dữ liệu đã thay đổi.')
            changed=c.execute("UPDATE orders SET expected_at=? WHERE order_id=? AND as_of=? AND status='open'",
                              (eta.strftime('%Y-%m-%d'),order_id,day)).rowcount
            if changed!=1:raise ValueError('Không tìm thấy đơn chờ.')
            c.execute('UPDATE revision SET value=value+1 WHERE as_of=?',(day,))
            self.audit(c,'reschedule',{'order_id':order_id,'reason':reason})
    def runs(self):
        with self.connect() as c:
            return pd.read_sql_query('SELECT run_id,as_of,revision,status,created_at FROM runs ORDER BY created_at DESC',c)
    def log(self):
        with self.connect() as c:return pd.read_sql_query('SELECT * FROM audit ORDER BY id DESC LIMIT 100',c)
