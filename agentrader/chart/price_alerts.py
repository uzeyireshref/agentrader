"""Persistent closed-candle and sampled live-candle alerts. Local history only; no order adapter."""
from agentrader.shared.market_environment import ENVIRONMENT
from contextlib import closing
from decimal import Decimal
import hashlib,json,math,re,threading,time,uuid,logging
from agentrader.migrations import connect
from agentrader.chart.chart_clock import POLICY
from agentrader.chart.drawings.service import DrawingError,DrawingConflict,DrawingNotFound
from agentrader.chart.chart_precision import decimal_text
from agentrader.shared.market_data import INTERVALS,SOURCE
from agentrader.shared.market_feed import BindingContextBatch, age_binding_context
from agentrader.chart.alert_timeframes import align,intervals
from agentrader.chart.alert_intrabar import step as intrabar_step, supersede_pending
from agentrader.chart.alert_channels import validate_channels
from agentrader.chart.alert_schedule import validate_schedule,apply_notification_schedule
from agentrader.chart.alert_conditions import conditions,evaluate_all
from agentrader.chart.alarm_numbers import UncertainComparison

class AlertError(DrawingError):code='INVALID_ALERT'

def _definition(v):
    if isinstance(v,dict) and 'notification_channels' in v:
        channels=validate_channels(v['notification_channels'])
        checked=definition({k:x for k,x in v.items() if k!='notification_channels'})
        return {**checked,'notification_channels':channels}
    if isinstance(v,dict) and 'notification_schedule' in v:
        schedule=validate_schedule(v['notification_schedule'])
        checked=definition({k:x for k,x in v.items() if k!='notification_schedule'})
        return {**checked,'notification_schedule':schedule}
    if isinstance(v,dict) and v.get('schema')=='technical-alert/4':
        if v.get('evaluation')!='intrabar' or v.get('frequency') not in ('once','bar','minute'):raise AlertError()
        checked=definition({k:x for k,x in v.items() if k!='evaluation'}|{'schema':'technical-alert/3','frequency':'bar_close'})
        return {**checked,'schema':'technical-alert/4','evaluation':'intrabar','frequency':v['frequency']}
    if isinstance(v,dict) and v.get('schema')=='technical-alert/3':
        original=v['conditions'];prepared=[]
        for c in original:
            if not isinstance(c,dict) or set(c)!={'interval','left','right','upper','operator','bars'} or c['interval'] not in INTERVALS:raise AlertError()
            prepared.append({k:x for k,x in c.items() if k!='interval'})
        checked=definition({**v,'schema':'technical-alert/2','conditions':prepared})
        checked.update(schema='technical-alert/3',conditions=[{**c,'interval':o['interval']} for c,o in zip(checked['conditions'],original)])
        checked['interval']=min((c['interval'] for c in checked['conditions']),key=lambda i:INTERVALS[i])
        return checked
    multi=isinstance(v,dict) and v.get('schema')=='technical-alert/2'
    if multi:
        if set(v)!={'schema','name','symbol','interval','frequency','expires_at','message','match','conditions'}:raise AlertError()
        try:checked=conditions(v['conditions'],v['match'],v['symbol'])
        except (ValueError,KeyError,TypeError,ArithmeticError):raise AlertError() from None
        base=definition({k:v[k] for k in ('name','symbol','interval','frequency','expires_at','message')}|{'operator':'above','price':'1'})
        return {**{k:base[k] for k in ('name','symbol','interval','frequency','expires_at','message')},'schema':'technical-alert/2','match':v['match'],'conditions':checked}
    if not isinstance(v,dict) or set(v)!={'name','symbol','interval','operator','price','frequency','expires_at','message'}:raise AlertError()
    if not isinstance(v['name'],str) or not 1<=len(v['name'].strip())<=80 or not isinstance(v['message'],str) or len(v['message'])>1000:raise AlertError()
    if not isinstance(v['symbol'],str) or not re.fullmatch('[A-Z0-9]{3,24}',v['symbol']) or v['interval'] not in INTERVALS:raise AlertError()
    if v['operator'] not in ('cross','cross_up','cross_down','above','below') or v['frequency'] not in ('once','bar_close'):raise AlertError()
    end=v['expires_at']
    if end is not None and (type(end) not in (int,float) or not math.isfinite(end) or end<=0):raise AlertError()
    try:price=decimal_text(v['price'],positive=True)
    except ValueError:raise AlertError() from None
    return {**v,'name':v['name'].strip(),'price':price}

def definition(value):
    try:return _definition(value)
    except (ValueError,TypeError,KeyError,ArithmeticError,OverflowError):raise AlertError() from None

class PriceAlerts:
    def __init__(self,database,owner,clock=time.time):self.database,self.owner,self.clock=database,owner,clock
    def list(self):
        with closing(connect(self.database)) as db:
            items = []
            for row in db.execute('SELECT * FROM app_price_alerts WHERE owner=? ORDER BY rowid DESC',(self.owner,)):
                checkpoint = json.loads(row['checkpoint'])
                item = dict(id=row['id'],revision=row['revision'],definition=json.loads(row['body']),
                            state=row['state'],readiness=checkpoint.get('readiness','WAITING_DATA'))
                for key in ('pending_calculation','unresolved_calculation'):
                    if key in checkpoint:
                        item[key] = {field:checkpoint[key][field] for field in ('time','reason')}
                items.append(item)
            return items
    def events(self):
        with closing(connect(self.database)) as db:return [json.loads(r['body']) for r in db.execute('SELECT body FROM app_price_alert_events WHERE owner=? ORDER BY created_at DESC,rowid DESC LIMIT 100',(self.owner,))]
    def save(self,value,alert_id=None,revision=0):
        value=definition(value)
        if value['expires_at'] is not None and value['expires_at']<=self.clock():raise AlertError()
        with closing(connect(self.database)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if alert_id:
                row=db.execute('SELECT revision FROM app_price_alerts WHERE owner=? AND id=?',(self.owner,alert_id)).fetchone()
                if not row:raise DrawingNotFound()
                if type(revision) is not int or row['revision']!=revision:raise DrawingConflict()
                db.execute('UPDATE app_price_alerts SET revision=?,body=?,state=?,checkpoint=? WHERE owner=? AND id=?',(revision+1,json.dumps(value),'ACTIVE','{}',self.owner,alert_id))
            else:
                alert_id=uuid.uuid4().hex;db.execute('INSERT INTO app_price_alerts VALUES (?,?,?,?,?,?)',(self.owner,alert_id,1,json.dumps(value),'ACTIVE','{}'))
        return next(x for x in self.list() if x['id']==alert_id)
    def action(self,alert_id,revision,action):
        if action not in ('pause','resume','delete') or type(revision) is not int:raise AlertError()
        with closing(connect(self.database)) as db,db:
            db.execute('BEGIN IMMEDIATE');r=db.execute('SELECT * FROM app_price_alerts WHERE owner=? AND id=?',(self.owner,alert_id)).fetchone()
            if not r:raise DrawingNotFound()
            if r['revision']!=revision:raise DrawingConflict()
            if action=='delete':db.execute('DELETE FROM app_price_alerts WHERE owner=? AND id=?',(self.owner,alert_id))
            else:
                d=json.loads(r['body'])
                if action=='resume' and d['expires_at'] is not None and d['expires_at']<=self.clock():raise AlertError()
                db.execute('UPDATE app_price_alerts SET revision=revision+1,state=?,checkpoint=? WHERE owner=? AND id=?',('PAUSED' if action=='pause' else 'ACTIVE','{}',self.owner,alert_id))
    def process(self,alert_id,context,boot,*,expected_revision=None):
        captured, wall = time.monotonic(), self.clock()
        sources = (context or {}).get('_source_contexts')
        contexts = tuple(sources.values()) if sources is not None else (context,)
        with closing(connect(self.database)) as db:
            r=db.execute('SELECT * FROM app_price_alerts WHERE owner=? AND id=?',(self.owner,alert_id)).fetchone()
            if not r or r['state']!='ACTIVE' or (expected_revision is not None and r['revision']!=expected_revision):
                return
            d=json.loads(r['body']);state=json.loads(r['checkpoint']);now=self.clock()

            def store(event=None, next_state='ACTIVE'):
                checkpoint = json.dumps(state)
                if event is None and next_state == 'ACTIVE' and checkpoint == r['checkpoint']:
                    return
                with db:
                    if event is not None:
                        db.execute('BEGIN IMMEDIATE')
                        current = self.clock()
                        elapsed = (time.monotonic() - captured) * 1000
                        untrusted = abs((current - wall) * 1000 - elapsed) > POLICY['wall_jump_ms']
                        if d['expires_at'] is not None and current >= d['expires_at']:
                            return
                        for source in contexts:
                            aged = age_binding_context(source, elapsed, clock_untrusted=untrusted)
                            if (aged or {}).get('timing', {}).get('state') != 'FRESH':
                                return
                    changed = db.execute(
                        """UPDATE app_price_alerts SET state=?,checkpoint=?
                           WHERE owner=? AND id=? AND revision=? AND state='ACTIVE' AND checkpoint=?""",
                        (next_state, checkpoint, self.owner, alert_id, r['revision'], r['checkpoint']),
                    )
                    if changed.rowcount and event is not None:
                        db.execute('INSERT OR IGNORE INTO app_price_alert_events VALUES (?,?,?,?,?)',
                                   (self.owner, event['id'], alert_id, now, json.dumps(event)))

            if d['expires_at'] is not None and now>=d['expires_at']:
                store(next_state='EXPIRED')
                return
            if d.get('schema')=='technical-alert/4':
                decision=intrabar_step(d,(context or {}).get('_source_contexts',{}),state,boot)
                if decision:
                    event_id=hashlib.sha256(json.dumps([self.owner,alert_id,r['revision'],decision['token']],separators=(',',':')).encode()).hexdigest()
                    event=dict(id=event_id,alert_id=alert_id,revision=r['revision'],name=d['name'],symbol=d['symbol'],interval=d['interval'],operator='compound',level='',definition=d,created_at=now,message=d['message'],delivery='LOCAL_HISTORY',order_authority=False,evaluation='intrabar',**decision)
                    allowed=apply_notification_schedule(event,d,now)
                    if not allowed and d['frequency']=='once':
                        if state.get('silent_once_bar')==decision['candle_time']:store();return
                        state['silent_once_bar']=decision['candle_time']
                    store(event, 'TRIGGERED' if d['frequency']=='once' and allowed else 'ACTIVE')
                    return
                store();return
            if d.get('schema')=='technical-alert/3':context=align(d,(context or {}).get('_source_contexts',{}))
            if context and context.get('_alignment_wait'):
                state.update(readiness='WAITING_ALIGNMENT');store();return
            c=context or {};ident=c.get('identity',{});rows=c.get('rows',[])
            valid=(c.get('transport_state')=='LIVE' and c.get('timing',{}).get('state')=='FRESH' and c.get('quality',{}).get('state')=='OK' and ident==dict(source=SOURCE,environment=ENVIRONMENT,product='USD-M',price_type='LAST_PRICE',symbol=d['symbol'],interval=d['interval']))
            closed=[x for x in rows if x.get('closed')]
            try:
                if len(closed)<2:valid=False
                for x in closed:
                    if x.get('exact',{}).get('state')!='VERIFIED' or not Decimal(x['exact']['close']).is_finite() or Decimal(x['exact']['close'])<=0:valid=False
                if any(y['time']-x['time']!=INTERVALS[d['interval']]//1000 for x,y in zip(closed,closed[1:])):valid=False
            except (KeyError,ValueError,TypeError,ArithmeticError):valid=False
            if not valid:state.update(readiness='WAITING_DATA',reseed=True);store();return
            latest=closed[-1]['time'];epoch=c.get('stream_epoch')
            if not epoch:state.update(readiness='WAITING_DATA',reseed=True);store();return
            pending=state.get('pending_calculation')
            continuous=state.get('epoch')==epoch and not state.get('reseed')
            retry=continuous and pending is not None and pending['time']==latest
            last=state.get('last_time', pending['time'] if pending else latest)
            if continuous and latest < (pending['time'] if pending else last):return
            if pending and not retry:supersede_pending(state)
            if not continuous or state.get('boot')!=boot and not retry or retry and pending['seed']:
                readiness='READY'
                if d.get('schema') in ('technical-alert/2','technical-alert/3'):
                    try:evaluate_all(d,closed,c.get('_aligned_rows'))
                    except UncertainComparison as exc:
                        state.update(boot=boot,epoch=epoch,reseed=False,readiness='WAITING_CALCULATION',
                                     pending_calculation=dict(time=latest,reason=str(exc),seed=True));store();return
                    except (ValueError,TypeError,KeyError,ArithmeticError):readiness='WAITING_CALCULATION'
                state.pop('pending_calculation',None)
                state.update(boot=boot,epoch=epoch,last_time=latest,reseed=False,readiness=readiness);store();return
            if not retry and latest<=last:return
            state['readiness']='READY'
            previous_attempt=pending['time'] if pending and not retry else last
            if not retry and latest-previous_attempt!=INTERVALS[d['interval']]//1000:
                state['last_time']=latest;store();return
            old,cur=closed[-2:];checks=None
            if d.get('schema') in ('technical-alert/2','technical-alert/3'):
                try:hit,checks=evaluate_all(d,closed,c.get('_aligned_rows'))
                except UncertainComparison as exc:
                    state.update(boot=boot,readiness='WAITING_CALCULATION',
                                 pending_calculation=dict(time=latest,reason=str(exc),seed=False));store();return
                except (ValueError,TypeError,KeyError,ArithmeticError):
                    if retry:
                        state.update(readiness='WAITING_CALCULATION');store();return
                    state.update(readiness='WAITING_CALCULATION',last_time=latest);store();return
            else:
                a,b=Decimal(old['exact']['close']),Decimal(cur['exact']['close']);level=Decimal(d['price'])
                hit={'cross':a<level<=b or a>level>=b,'cross_up':a<level<=b,'cross_down':a>level>=b,'above':b>level,'below':b<level}[d['operator']]
            state.pop('pending_calculation',None)
            state.update(last_time=latest,boot=boot)
            if hit:
                event_id=hashlib.sha256(json.dumps([self.owner,alert_id,r['revision'],latest],separators=(',',':')).encode()).hexdigest()
                event=dict(id=event_id,alert_id=alert_id,revision=r['revision'],name=d['name'],symbol=d['symbol'],interval=d['interval'],operator=d.get('operator','compound'),level=d.get('price',''),conditions=checks,definition=d,source_closes={k:v[-1]['time'] for k,v in c.get('_aligned_rows',{}).items()},close=cur['exact']['close'],candle_time=latest,created_at=now,message=d['message'],delivery='LOCAL_HISTORY',order_authority=False)
                allowed=apply_notification_schedule(event,d,now)
                store(event, 'TRIGGERED' if d['frequency']=='once' and allowed else 'ACTIVE')
                return
            store()

class PriceAlertWorker:
    def __init__(self,service,hub):self.service,self.hub=service,hub;self.stop=threading.Event();self.feeds={};self.missing={};self.boot=uuid.uuid4().hex;self.thread=None;self.error=None
    def start(self):
        self.thread=threading.Thread(target=self.run,name='price-alerts',daemon=True);self.thread.start()
    def tick(self):
        self.error = None
        items = [item for item in self.service.list() if item['state'] == 'ACTIVE']
        now = self.service.clock()
        keys = {(item['definition']['symbol'], period)
                for item in items
                if item['definition']['expires_at'] is None or item['definition']['expires_at'] > now
                for period in intervals(item['definition'])}
        from agentrader.shared.market_feed import required_subscriptions
        self.missing = required_subscriptions(self.hub,self.feeds,keys,self.missing,now)
        self.error = next((v['reason'] for v in self.missing.values()),None)
        snapshots = BindingContextBatch(self.hub)
        def observed(symbol,period):
            context=snapshots.get(symbol,period)
            return context if (symbol,period) in self.feeds else None
        for item in items:
            d = item['definition']
            symbol = d['symbol']
            if d['expires_at'] is not None and d['expires_at'] <= now:
                context = None
            elif d.get('schema') in ('technical-alert/3', 'technical-alert/4'):
                context = {'_source_contexts': {period: observed(symbol,period) for period in intervals(d)}}
            else:
                context = observed(symbol,d['interval'])
            self.service.process(item['id'], context, self.boot, expected_revision=item['revision'])
    def run(self):
        while not self.stop.is_set():
            try:self.tick()
            except Exception:
                self.error='ALERT_WORKER_ERROR';logging.getLogger(__name__).exception('Price alert worker cycle failed')
            self.stop.wait(1)
    def close(self):
        self.stop.set()
        if self.thread:self.thread.join(timeout=15)
        for f in self.feeds.values():self.hub.release(f)
        self.feeds.clear()
