"""One neutral hedge session, one budget and one durable stop barrier."""
import json
import time

from agentrader.bot.batch_cancel import OwnedBatchCancel
from agentrader.shared.exchange import ExchangeError
from agentrader.shared.errors import MarketDataDeferred
from agentrader.bot.strategy_market import EntryPriceDeferred, no_send_reason
from agentrader.bot.neutral_plan import compile_neutral,validate_neutral
from agentrader.bot.grid_cells import CellOrders
from agentrader.bot.single_recovery import read_bound_algo
from agentrader.bot.order_rules import validate_order
from agentrader.bot.plans import digest,timestamp
from agentrader.bot.portfolio import Exposure
from agentrader.bot.risk import exceeds, number
from agentrader.bot.v2_preflight import read_many
from agentrader.bot.v2_preflight import collect_flat_snapshot,collateral_usdt,current_collateral,fresh
from agentrader.bot.v2_runner import V2Runner,NORMAL_TERMINAL,ALGO_TERMINAL
from agentrader.bot.history import income_history
from datetime import datetime,timezone


class NeutralGridRunner(V2Runner):
    def _scope(self,s,entry=False):
        row=self.service.show(s['plan_ref']['plan_id'],s['plan_ref']['version'])
        if (s.get('engine')!='neutral-v2' or s.get('account_ref')!=self.account_ref or
                row['state'] not in ('EXECUTING','MANAGING','NEEDS_REVIEW') or
                row['session_id']!=s['id'] or row['action_id']!=s['entry_id'] or
                row['digest']!=s['plan_ref']['digest'] or digest(s['plan'])!=row['digest']):
            raise ValueError('Neutral plan/oturum/hesap sahipliği uyuşmuyor.')
        validate_neutral(s['plan']);c=s['compiled']
        core={k:c[k] for k in ('plan_digest','slots','notional_ceiling','exposures','budgets','anchor_price')}
        if c['plan_digest']!=row['digest'] or digest(core)!=c['compiled_digest']:
            raise ValueError('Neutral derleme özeti uyuşmuyor.')
        self.book.assert_binding(s['id'],self.service.owner,row['digest'],c['exposures'])
        for seq,r in enumerate(s['orders']):
            p=self._params(s,r['kind'],r['cell'],r['position_side'],r['proposal']['params']['quantity'],seq)
            if r['proposal']['path']!='/fapi/v1/order' or r['proposal']['params']!=p:
                raise ValueError('Neutral hücre emri onaylanan kapsamla uyuşmuyor.')
        generations={};seen=set();active_keys=set()
        for p in s['protections']:
            expected=self._protection_params(s,p['leg'],p['params']['type'],p['generation'])
            key=p['leg'],p['params']['type'];identity=(*key,p['generation'])
            if (p['path']!='/fapi/v1/algoOrder' or p['params']!=expected or identity in seen or
                    p['generation']!=generations.get(key,-1)+1 or type(p.get('retired_flat'))is not bool):
                raise ValueError('Neutral koruma parametresi onaylanan sınırla uyuşmuyor.')
            seen.add(identity);generations[key]=p['generation']
            if not p['retired_flat']:
                if key in active_keys:raise ValueError('Neutral koruma nesli önceki nesil emekli edilmeden değiştirilemez.')
                active_keys.add(key)
            if p['retired_flat']:
                saved=self.store.intent(p['params']['clientAlgoId'])
                if not saved or saved['state'] not in ('CANCELED','EXPIRED'):
                    raise ValueError('Neutral flat koruma emekliliği doğrulanmış terminal kayıt gerektirir.')
        if entry:
            if (s['phase']!='ACTIVE' or self.store.halt_reason() or self.store.unresolved_account_command() or
                    self.store.db.execute('SELECT 1 FROM control WHERE name=?',('entry_revoked:'+s['entry_id'],)).fetchone()):
                raise ValueError('Neutral yeni giriş yetkisi durdurulmuş veya süresi dolmuş.')
            self._opening_deadline(s,row).check()
        return row

    def _opening_deadline(self,s,row):
        for order in s['orders']:
            if order['kind'] != 'OPEN':
                continue
            first = self.store.intent(order['proposal']['params']['newClientOrderId'])
            if (first and first['state'] in ('NEW','PARTIALLY_FILLED','FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH')
                    and json.loads(first['response'] or '{}').get('orderId') is not None):
                return self.service.entry_deadline(row, first=False)
        return self.service.entry_deadline(row)

    def _session(self,sid):
        rows=[s for s in self.store.sessions() if s['id']==sid and s.get('engine')=='neutral-v2']
        if len(rows)!=1:raise ValueError('Etkin neutral oturumu bulunamadı.')
        self._scope(rows[0]);return rows[0]

    def open(self,plan_id,version,execute=False,*,expected_preflight=None,entry_deadline=None,_authorize=None,defer_management=False):
        if execute:
            from agentrader.shared.restore_fence import require_reviewed
            require_reviewed(self.store)
        from agentrader.shared.mutation_deadline import execution_authority
        row=self.service.show(plan_id,version)
        if execute:
            from agentrader.bot.cancel_timers import assert_entry_allowed
            assert_entry_allowed(self.store,row['plan']['symbol'],self.account_ref)
        if _authorize is not None and (not execute or expected_preflight is None or entry_deadline is None):
            raise ValueError('NEUTRAL terminal onayı incelenmiş ve süreli plan gerektirir.')
        required_state = 'PENDING_APPROVAL' if _authorize is not None else 'AUTHORIZED'
        if row['state']!=required_state or self.store.halt_reason() or self.store.unresolved_account_command():
            raise ValueError('Neutral başlangıcı için geçerli, engellenmemiş plan yetkisi gerekli.')
        snap=self._snapshot(row['plan']['symbol']);compiled=compile_neutral(row['plan'],snap,self.limits)
        if execute and expected_preflight is not None:
            from agentrader.bot.preflight_identity import preflight_fingerprint,PreflightChanged
            if compiled['state']!='READY' or preflight_fingerprint(compiled)!=expected_preflight:
                raise PreflightChanged('Reviewed neutral grid changed before reservation')
        if not execute or compiled['state']!='READY':
            if compiled['state']=='READY':compiled['portfolio_risk']=self._joint_risk(snap,[Exposure(**e) for e in compiled['exposures']])
            return compiled|{'executed':False}
        if _authorize is not None:
            _authorize()
            row = self.service.show(plan_id, version)
        deadline = self.service.entry_deadline(row)
        sid='neutral-'+digest([plan_id,version,row['digest']])[:24]
        with self._claim_opening(row, sid, compiled, snap) as (db, entry_id):
            s=dict(id=sid,engine='neutral-v2',active=True,status='OPENING',phase='ACTIVE',entry_id=entry_id,
                   symbol=row['plan']['symbol'],account_ref=self.account_ref,plan=row['plan'],compiled=compiled,
                   plan_ref={'plan_id':plan_id,'version':version,'digest':row['digest']},orders=[],protections=[],
                   started_ms=int(time.time()*1000)+getattr(self.x,'offset_ms',0),cursor=0)
            self.store.create_session(s, _db=db)
        try:
            if defer_management:
                # A durable claim is sufficient for the worker to discover the session.
                # The first physical order still needs the original approval deadline.
                return {'state':'NEUTRAL_OPENING','session_id':sid,'executed':False}
            with execution_authority(deadline, entry_deadline):
                return self.manage(sid,execute=True)
        except Exception:
            self.service.outcome(plan_id,version,'NEEDS_REVIEW')
            self.store.halt('Neutral başlangıcı uzlaştırılmalı; aynı giriş tekrar gönderilmez.')
            raise

    def stop(self,sid,*,close_position=False,execute=False,deadline=None):
        if execute:
            from agentrader.shared.restore_fence import require_reviewed
            require_reviewed(self.store)
        s=self._session(sid)
        phase='STOPPING' if close_position else 'DRAINING'
        if not execute:return {'state':'NEUTRAL_STOP_PREVIEW','session_id':sid,'next_phase':phase,'executed':False}
        if s['phase']!='STOPPING':
            s.update(phase=phase,stop_reason='Kullanıcı neutral yeni girişlerini durdurdu.')
            self.store.save_session(s,deadline=deadline)
        report=self.manage(sid,True)
        for _ in range(4):
            if report['state']!='NEUTRAL_PROTECTION_RETIRED':break
            report=self.manage(sid,True)
        return report

    def _post(self,s,proposal,*,entry=False):
        try:return super()._post(s,proposal,entry=entry)
        except (TypeError,AttributeError,KeyError):
            cid=proposal['params'].get('clientAlgoId',proposal['params'].get('newClientOrderId'))
            if self.store.intent(cid):self.store.update(cid,'UNKNOWN',{'reason':'MALFORMED_RESPONSE'})
            self.store.halt('Neutral koruma yanıtı doğrulanamadı; yeniden POST yok.')
            raise ExchangeError('Neutral koruma yanıtı geçersiz; kayıtlı kimlikle uzlaştırılmalı.',delivery_status='UNKNOWN') from None

    def _stop(self,s,reason):
        s.update(phase='STOPPING',stop_reason=reason);self._save(s)

    def _params(self,s,kind,cell,side,quantity,seq):
        if kind not in ('OPEN','REDUCE','CLOSE') or side not in ('LONG','SHORT'):
            raise ValueError('Neutral emir rolü/tarafı geçersiz.')
        q=number(quantity)
        capacity=sum((number(c['quantity']) for c in s['compiled']['slots'] if c['position_side']==side),number(0))
        if not 0<q<=capacity:raise ValueError('Neutral emir miktarı taraf kapasitesini aşıyor.')
        opening=kind=='OPEN'
        p={'symbol':s['symbol'],'side':('BUY' if side=='LONG' else 'SELL') if opening else ('SELL' if side=='LONG' else 'BUY'),
           'positionSide':side,'type':'MARKET' if kind=='CLOSE' else 'LIMIT','quantity':str(q),
           'newClientOrderId':s['entry_id'] if seq==0 else self._id(s,['neutral',seq])}
        if kind=='CLOSE':
            if cell is not None:raise ValueError('Global neutral kapanışı hücreye bağlanamaz.')
        else:
            if type(cell)is not int or not 0<=cell<len(s['compiled']['slots']):raise ValueError('Neutral hücre kimliği geçersiz.')
            slot=s['compiled']['slots'][cell]
            if slot['position_side']!=side or q>number(slot['quantity']) or opening and q!=number(slot['quantity']):
                raise ValueError('Neutral hücre tarafı/miktarı uyuşmuyor.')
            p.update(price=slot['lower'] if opening==(side=='LONG') else slot['upper'],
                     timeInForce='GTC',selfTradePreventionMode='EXPIRE_BOTH')
        return p

    def _protection_params(self,s,side,kind,generation):
        if side not in ('LONG','SHORT') or kind not in ('STOP_MARKET','TAKE_PROFIT_MARKET') or type(generation)is not int or generation<0:
            raise ValueError('Neutral koruma rolü geçersiz.')
        lower=(side=='LONG')==(kind=='STOP_MARKET')
        return {'symbol':s['symbol'],'side':'SELL' if side=='LONG' else 'BUY','positionSide':side,
                'type':kind,'closePosition':'true','triggerPrice':str(number(s['plan']['stop']['lower' if lower else 'upper'])),
                'workingType':'MARK_PRICE','algoType':'CONDITIONAL',
                'clientAlgoId':self._id(s,['neutral-protection',side,kind,generation])}

    def _results(self,s):
        result={}
        for r in s['orders']:
            p=r['proposal']['params'];cid=p['newClientOrderId'];saved=self.store.intent(cid)
            if saved is None or saved['state']=='REJECTED':
                a=p|dict(clientOrderId=cid,origQty=p['quantity'],executedQty='0',status='REJECTED',updateTime=0)
                previous=json.loads(saved['response']) if saved and saved['response'] else {}
                if previous.get('delivery_status') in ('NOT_SENT','REJECTED') and previous.get('orderId') is None:
                    a.update({key:previous[key] for key in ('delivery_status','code','pre_dispatch_check') if key in previous})
                if reason := no_send_reason(previous):
                    a.update(reason=reason, delivery_status='NOT_SENT')
            elif saved['state']=='FILLED' and saved.get('response'):a=json.loads(saved['response'])
            else:a=self.x.get('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':cid})
            if (saved and (saved['path']!='/fapi/v1/order' or json.loads(saved['params'])!=p) or
                    any(a.get(k)!=p[k] for k in ('symbol','side','positionSide','type')) or
                    a.get('clientOrderId')!=cid or number(a['origQty'])!=number(p['quantity']) or
                    p['type']=='LIMIT' and (number(a.get('price',0))!=number(p['price']) or
                        a.get('timeInForce')!='GTC' or a.get('selfTradePreventionMode')!='EXPIRE_BOTH')):
                raise ValueError('Neutral normal emir niyeti/borsa yanıtı uyuşmuyor.')
            if saved and saved.get('response'):
                old=json.loads(saved['response'])
                if old.get('orderId') is not None and str(old['orderId'])!=str(a.get('orderId')):
                    raise ValueError('Neutral istemci kimliği başka borsa emri için kullanılmış.')
            self.journal.register(cid,s['id'],s['symbol'],p['side'],p['quantity'])
            self.journal.observe(cid,digest(a),status='EXPIRED' if a['status']=='EXPIRED_IN_MATCH' else a['status'],
                                 cumulative_filled=a['executedQty'],observed_ms=int(a.get('updateTime',0)))
            if saved:self.store.update(cid,a['status'],a)
            result[cid]=a
        return result

    def _algos(self,s):
        result={}
        for p in s['protections']:
            cid=p['params']['clientAlgoId'];saved=self.store.intent(cid)
            if saved:
                previous=json.loads(saved['response'] or 'null') or {}
                local_only=saved['state']=='REJECTED' and previous.get('algoId') is None
                a=(p['params']|{'algoStatus':'REJECTED'} if local_only else
                   read_bound_algo(self.x,p['params'],previous))
                result[cid]=a
                if not local_only:
                    if previous.get('algoId') is not None and previous['algoId']!=a.get('algoId'):
                        raise ValueError('Neutral koşullu istemci kimliği yeniden kullanılmış.')
                    if previous.get('algoStatus') in ALGO_TERMINAL and previous['algoStatus']!=a.get('algoStatus'):
                        raise ValueError('Neutral koşullu terminal durum kanıtı geriledi.')
                    before,after=previous.get('updateTime'),a.get('updateTime')
                    if not (type(before) is int and type(after) is int and after<before):
                        self.store.update(cid,a.get('algoStatus','UNKNOWN'),a)
        return result

    def _owned(self,s,results=None,algos=None,*,verified_trades=None):
        from agentrader.bot.account_ownership import AccountOwnership, PositionQuantityMismatch
        observed={} if verified_trades is not None else None
        ownership = AccountOwnership(self,session_views={s['id']:s})
        closing = s['id'] if observed is not None else None
        evidence = (s['id'], results, algos) if results is not None and algos is not None else None
        try:
            proof = ownership.verify(verified_trades=observed, closing_session=closing, neutral_evidence=evidence)
        except PositionQuantityMismatch:
            if evidence is None:
                raise
            fresh = (s['id'], self._results(s), self._algos(s))
            ownership.verify(closing_session=closing, neutral_evidence=fresh)
            # Other decisions in this turn still refer to the old order snapshot.
            raise MarketDataDeferred() from None
        if verified_trades is not None:verified_trades.extend(observed[s['id']])
        return {side:proof['positions'].get((s['symbol'],side),number(0)) for side in ('LONG','SHORT')}

    def _inventory(self,s,cells,index):
        inventory = cells.inventory(index, number(0))
        if not 0<=inventory<=number(s['compiled']['slots'][index]['quantity']):
            raise ValueError('Neutral hücre envanteri sınırı aşıldı.')
        return inventory

    def _cancelled_by_us(self,path,params):
        cid=digest(json.dumps([path,params],sort_keys=True))
        return self.store.db.execute('SELECT 1 FROM v2_cancellations WHERE command_id=?',(cid,)).fetchone() is not None

    def _ensure_protections(self,s,amounts,algos,mark,info,execute):
        from agentrader.bot.history import native_child_identity_pending

        for p in s['protections']:
            a=algos.get(p['params']['clientAlgoId'])
            if p.get('retired_flat') and a is not None and (a.get('algoStatus') not in ('CANCELED','EXPIRED') or
                    a.get('actualOrderId') not in (None,'','0',0)):
                self._stop(s,'Emekli neutral koruma beklenmeyen duruma geçti.');return None
        for side in sorted(('LONG','SHORT'),key=lambda side:not bool(amounts[side])):
            for p in [p for p in s['protections'] if p['leg']==side and not p.get('retired_flat')]:
                a=algos.get(p['params']['clientAlgoId'])
                if a is not None and (a.get('algoStatus') in ('TRIGGERING','TRIGGERED','FINISHED','REJECTED') or
                        a.get('actualOrderId') not in (None,'','0',0)):
                    self._stop(s,'Neutral koşullu koruma tetiklendi/tüketildi.');return None
                if not amounts[side] and a is not None:
                    cid=p['params']['clientAlgoId'];status=a.get('algoStatus')
                    if status=='NEW':
                        if not execute:
                            return {'state':'NEUTRAL_PROTECTION_RETIRE_REQUIRED','session_id':s['id'],
                                    'executed':False,'reconciliation_pending':native_child_identity_pending(algos)}
                        self._cancel('/fapi/v1/algoOrder',{'clientAlgoId':cid})
                        retired=read_bound_algo(self.x,p['params'],a)
                        if retired.get('algoStatus') not in ('CANCELED','EXPIRED') or retired.get('actualOrderId') not in (None,'','0',0):
                            raise ValueError('Flat tarafın eski neutral koruması terminal değil.')
                        self.store.update(cid,retired['algoStatus'],retired)
                        p['retired_flat']=True;self._save(s)
                        return {'state':'NEUTRAL_PROTECTION_RETIRED','session_id':s['id'],'executed':True}
                    if status=='EXPIRED' or status=='CANCELED' and self._cancelled_by_us('/fapi/v1/algoOrder',{'clientAlgoId':cid}):
                        p['retired_flat']=True;self._save(s)
                    else:self._stop(s,'Neutral koruma kullanıcı/borsa tarafından değiştirildi.');return None
            if not amounts[side]:continue
            for kind in ('STOP_MARKET','TAKE_PROFIT_MARKET'):
                previous=[p for p in s['protections'] if p['leg']==side and p['params']['type']==kind]
                active=[p for p in previous if not p.get('retired_flat')]
                if len(active)>1:raise ValueError('Neutral tarafta birden fazla etkin koruma nesli var.')
                if not active:
                    generation=max((p['generation'] for p in previous),default=-1)+1
                    params=self._protection_params(s,side,kind,generation)
                    p=validate_order(params,info,'hedge','CLOSE',mark['markPrice'],int(time.time()*1000))
                    p.update(leg=side,generation=generation,retired_flat=False);s['protections'].append(p);self._save(s)
                else:p=active[0]
                cid=p['params']['clientAlgoId'];a=algos.get(cid)
                if a is None:
                    if not execute:return {'state':'NEUTRAL_PROTECTION_REQUIRED','session_id':s['id'],'executed':False}
                    try:ack=self._post(s,p)
                    except ExchangeError as exc:
                        if exc.delivery_status not in ('NOT_SENT','REJECTED'):raise
                        self._stop(s,'Neutral koruma kesin reddedildi; envanter kapatılmalı.');return None
                    a=read_bound_algo(self.x,p['params'],ack);algos[cid]=a
                expected=p['params']
                if (a.get('algoStatus')!='NEW' or any(a.get(k)!=expected[k] for k in ('clientAlgoId','symbol','side','positionSide','workingType')) or
                        a.get('orderType',a.get('type'))!=kind or str(a.get('closePosition')).lower()!='true' or
                        number(a.get('triggerPrice',0))!=number(expected['triggerPrice'])):
                    self._stop(s,'Neutral etkin koruma doğrulanamadı.');return None
        return None

    def _risk(self,s):
        start=time.time();self.x.sync_time()
        account, config = read_many(self.x, (('/fapi/v3/account', None), ('/fapi/v1/accountConfig', None)))
        if config.get('canTrade')is not True:raise ValueError('Hesap işlem uygunluğu gerekli.')
        index=self.x.get('/fapi/v1/assetIndex',{'symbol':'USDTUSD'}) if config['multiAssetsMargin'] else None
        if index is not None:fresh(index,'USDTUSD',int(time.time()*1000)+getattr(self.x,'offset_ms',0),self.limits.max_age_seconds)
        end=int(time.time()*1000)+getattr(self.x,'offset_ms',0)
        midnight=datetime.fromtimestamp(end/1000,timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)
        rows=income_history(self.x,int(midnight.timestamp()*1000),end)
        relevant=[r for r in rows if r['incomeType'] in ('REALIZED_PNL','COMMISSION','FUNDING_FEE')]
        if any(r['asset']!='USDT' for r in relevant):raise ValueError('Neutral günlük varlık dönüşümü gerekli.')
        pnl=sum((number(r['income']) for r in relevant),number(0))
        assets=[a for a in account['assets'] if a['asset']=='USDT']
        if len(assets)!=1 or 'unrealizedProfit' not in assets[0]:raise ValueError('Neutral gerçekleşmemiş sonuç gerekli.')
        pnl+=min(number(assets[0]['unrealizedProfit']),number(0))
        result=self.book.evaluate({'collateral':str(current_collateral(self.x,account,config,index)),
            'daily_loss':str(max(-pnl,number(0))),'observed_at':start},self.limits,exchange=self.x)
        from agentrader.bot.stop_costs import stop_unit_costs
        own_loss=sum((number(e['quantity'])*sum(stop_unit_costs(
            number(e['entry']), number(e['stop']), number(e['notional_price'] or e['entry']))[:2])
            for e in s['compiled']['exposures']), number(0))
        if exceeds(own_loss, self.limits.max_trade_loss):
            raise ValueError('Neutral iki tarafının toplam stop/masraf riski güncel işlem sınırını aşıyor.')
        return result

    def _in_band(self, s, price):
        band = s['plan']['grid']
        return number(band['lower']) < price < number(band['upper'])

    def _global_stop_crossed(self, s, price):
        stop = s['plan']['stop']
        return price <= number(stop['lower']) or price >= number(stop['upper'])

    def _passive_open(self, params, price):
        limit = number(params['price'])
        return limit < price if params['positionSide'] == 'LONG' else limit > price

    def _entry_mark(self, s, params, data):
        mark = self._strategy_mark(s, data)
        if self._global_stop_crossed(s, mark.price):
            self._stop(s, 'Neutral global stop sınırı gönderim öncesi aşıldı.')
            raise EntryPriceDeferred('Neutral global stop sınırı aşıldı.')
        self._scope(s, entry=True)
        if not self._in_band(s, mark.price) or not self._passive_open(params, mark.price):
            raise EntryPriceDeferred('Neutral açılış fiyatı güncel banda/pasif tarafa uymuyor.')
        return mark

    def _submit(self,s,kind,slot,side,quantity,mark,info,amounts):
        import copy
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired, send_mutation
        started=time.time()
        base=copy.deepcopy(s);seq=len(s['orders']);params=self._params(s,kind,slot,side,quantity,seq)
        p=validate_order(params,info,'hedge','OPEN' if kind=='OPEN' else 'REDUCE',mark['markPrice'],int(time.time()*1000))
        record={'kind':kind,'cell':slot,'position_side':side,'proposal':p}
        if kind!='OPEN' and number(quantity)>abs(amounts[side]):raise ValueError('Neutral azaltma sahip olunan taraftan büyük.')
        deadline = None
        if kind=='OPEN':
            row=self._scope(s,entry=True)
            from agentrader.shared.mutation_deadline import limit_monitor_entry
            deadline = limit_monitor_entry(self._opening_deadline(s,row))
        s['orders'].append(record);self._save(s)
        cid=params['newClientOrderId'];self.journal.register(cid,s['id'],s['symbol'],params['side'],params['quantity'])
        if not self.store.reserve(cid,'/fapi/v1/order',params):raise ValueError('Neutral emir kimliği daha önce ayrılmış; yeniden POST yok.')
        try:
            check = 'RISK_AND_AUTHORITY'
            if kind=='OPEN':self._scope(s,entry=True);self._risk(s)
            check = 'OWNERSHIP_AND_INVENTORY'
            refreshed=self._results(base)
            latest_algos=self._algos(base)
            current=self._owned(base,refreshed,latest_algos)
            if kind == 'OPEN' and current != amounts:
                cells = CellOrders(base['orders'], refreshed)
                proven = {'LONG': number(0), 'SHORT': number(0)}
                for cell in base['compiled']['slots']:
                    leg = cell['position_side']
                    inventory = self._inventory(base, cells, cell['index'])
                    proven[leg] += inventory if leg == 'LONG' else -inventory
                if current == proven:
                    # A fill of an owned cell supersedes the planned opener. Re-plan protection first.
                    raise MarketDataDeferred()
            if current!=amounts:raise ValueError('Neutral gönderim öncesi envanter değişti.')
            if slot is not None:
                inventory=self._inventory(base,CellOrders(base['orders'],refreshed),slot)
                if kind=='OPEN' and inventory!=0 or kind=='REDUCE' and inventory!=number(quantity):
                    raise ValueError('Neutral gönderim öncesi hücre envanteri değişti.')
                if self._conflicts(params,refreshed):raise ValueError('Neutral son kontrolde kendi emriyle eşleşme riski var.')
            if kind!='CLOSE':
                check = 'ACTIVE_PROTECTION'
                active = [p for p in base['protections'] if not p.get('retired_flat')]
                if any(latest_algos.get(p['params']['clientAlgoId'], {}).get('algoStatus') != 'NEW' for p in active):
                    self._stop(s,'Neutral son gönderim kontrolünde koruma tüketildi.')
                    raise ValueError('Neutral koruma değişti; yeni normal emir gönderilmedi.')
            self.book.mark_submitted(s['id'])
            check = 'FINAL_AUTHORITY'
            if kind=='OPEN':self._scope(s,entry=True)
            if not 0<=time.time()-started<=self.limits.max_age_seconds:
                raise MarketDataDeferred()
            from agentrader.bot.order_send_guard import validate_before_send
            guard = (lambda data: self._entry_mark(s, params, data)) if kind == 'OPEN' else None
            check = 'FINAL_MARK_AND_FILTERS'
            market_mark = validate_before_send(self.x, [p], 'hedge', self.limits.max_age_seconds, market_guard=guard)
            if kind == 'OPEN':
                check = 'FINAL_PROTECTION_AND_AUTHORITY'
                from agentrader.bot.single_recovery import refresh_active_protections
                refresh_active_protections(self.x, self.store, s['id'], active, latest_algos)
                self._scope(s, entry=True)
            if not 0<=time.time()-started<=self.limits.max_age_seconds:
                raise MarketDataDeferred()
        except (ValueError, ExchangeError) as exc:
            evidence = {'delivery_status': 'NOT_SENT', 'pre_dispatch_check':check}
            if isinstance(exc, (EntryPriceDeferred, MarketDataDeferred, MutationDeadlineExpired)):
                evidence['reason'] = exc.reason
            self.store.update(cid, 'REJECTED', evidence)
            raise
        try:
            reply = (send_mutation(self.x, 'POST', '/fapi/v1/order', params, deadline, market_mark=market_mark)
                     if deadline is not None else self.x.request('POST','/fapi/v1/order',params))
        except ExchangeError as exc:
            evidence={'delivery_status':exc.delivery_status,'code':exc.code}
            if isinstance(exc, (MutationDeadlineExpired, MarketDataDeferred)):
                self.store.update(cid,'REJECTED',evidence|{'reason':exc.reason})
                raise
            self.store.update(cid,'REJECTED' if exc.delivery_status in ('NOT_SENT','REJECTED') else 'UNKNOWN',evidence)
            self.store.halt('Neutral emir yanıtı uzlaştırılmalı; yeniden POST yok.');raise
        if not isinstance(reply,dict) or reply.get('status') not in NORMAL_TERMINAL|{'NEW','PARTIALLY_FILLED'}:
            self.store.update(cid,'UNKNOWN',{'reason':'MALFORMED_RESPONSE'})
            self.store.halt('Neutral POST yanıtı doğrulanamadı; yeniden POST yok.')
            raise ExchangeError('Neutral emir yanıtı geçersiz; kayıtlı kimlikle uzlaştırılmalı.',delivery_status='UNKNOWN')
        self.store.update(cid,reply.get('status','UNKNOWN'),reply)
        return record

    def _conflicts(self,params,results):
        conflicts=[]
        if params['type']!='LIMIT':return conflicts
        for cid,a in results.items():
            if a['status'] in NORMAL_TERMINAL or a['side']==params['side']:continue
            if (params['side']=='BUY' and number(params['price'])>=number(a['price']) or
                    params['side']=='SELL' and number(params['price'])<=number(a['price'])):conflicts.append(cid)
        return conflicts

    def _cleanup(self,s,results,algos,mark,info,execute):
        from agentrader.bot.close_status import close_status, pending_close_order, read_open_protections
        from agentrader.bot.history import native_child_identity_pending

        def statuses(amounts, pending=()):
            if info is None:
                return []
            reserve=self.book.state(s['id'])
            open_algos=read_open_protections(self.x,algos)
            legs=[]
            for side in ('LONG','SHORT'):
                orders=[pending_close_order(self.store,cid,results[cid]['status']) for cid in pending
                        if results[cid]['positionSide']==side]
                leg=close_status(s,side,amounts[side],info,algos,reserve,orders,store=self.store,
                                 open_algos=open_algos,owner=self.service.owner)
                if pending and not orders and amounts[side]:
                    leg.update(blocker='CLOSE_BARRIER_PENDING',next_quantity='0')
                legs.append(leg)
            return legs

        pending=[cid for cid,a in results.items() if a['status'] not in NORMAL_TERMINAL]
        if pending:
            if not execute:
                return {'state':'NEUTRAL_CANCEL_REQUIRED','session_id':s['id'],'executed':False,
                        'reconciliation_pending':native_child_identity_pending(algos),
                        'close_status':statuses(self._owned(s,results,algos),pending)}
            for offset in range(0,len(pending),10):
                chunk=pending[offset:offset+10]
                if len(chunk)==1:self._cancel('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':chunk[0]})
                else:
                    report=OwnedBatchCancel(self.x,self.store).cancel(s['symbol'],chunk,owned_client_ids=set(results))
                    if report['unresolved']:raise ValueError('Neutral toplu iptali doğrulanamadı.')
            results=self._results(s);algos=self._algos(s)
            if any(a['status'] not in NORMAL_TERMINAL for a in results.values()):raise ValueError('Neutral iptal bariyeri terminal değil.')
        if s['phase']=='DRAINING':return None
        children={str(a['actualOrderId']) for a in algos.values() if a.get('actualOrderId') not in (None,'','0',0)}
        for a in self.x.get('/fapi/v1/openOrders', {'symbol':s['symbol']}):
            if a['symbol']!=s['symbol']:continue
            if str(a['orderId']) not in children:raise ValueError('Neutral temizliğinde yabancı alt emir var.')
            if not execute:
                return {'state':'NEUTRAL_CHILD_CANCEL_REQUIRED','session_id':s['id'],'executed':False,
                        'reconciliation_pending':native_child_identity_pending(algos)}
            query={'symbol':s['symbol'],'origClientOrderId':a['clientOrderId']};self._cancel('/fapi/v1/order',query)
            if self.x.get('/fapi/v1/order',query)['status'] not in NORMAL_TERMINAL:raise ValueError('Neutral alt emir terminal değil.')
        if native_child_identity_pending(algos):
            return {'state':'NEUTRAL_NATIVE_PENDING','session_id':s['id'],'executed':False}
        amounts=self._owned(s,results,algos)
        if any(amounts.values()):
            if info is None:return {'state':'NEUTRAL_CLOSE_REQUIRED','session_id':s['id'],'executed':False}
            legs=statuses(amounts)
            available=next((leg for leg in legs if number(leg['next_quantity'])>0),None)
            ready=available or next(leg for leg in legs if amounts[leg['position_side']])
            side=ready['position_side']
            if not execute or available is None:
                return {'state':'NEUTRAL_CLOSE_REQUIRED','session_id':s['id'],'position_side':side,'executed':False,
                        'close_status':legs,'net_position_amount':str(sum(amounts.values()))}
            self._submit(s,'CLOSE',None,side,available['next_quantity'],mark,info,amounts)
            return {'state':'NEUTRAL_CLOSE_SUBMITTED','session_id':s['id'],'position_side':side,'executed':True}
        for cid,a in algos.items():
            if a.get('algoStatus')=='NEW':
                if not execute:return {'state':'NEUTRAL_CLEANUP_REQUIRED','session_id':s['id'],'executed':False}
                self._cancel('/fapi/v1/algoOrder',{'clientAlgoId':cid})
                if read_bound_algo(self.x,{'clientAlgoId':cid},a).get('algoStatus') not in ALGO_TERMINAL:
                    raise ValueError('Neutral koruma temizliği terminal değil.')
            elif a.get('algoStatus') not in ALGO_TERMINAL:
                return {'state':'NEUTRAL_NATIVE_PENDING','session_id':s['id'],'executed':False}
        from agentrader.bot.history import record_closed_trade_proof
        verified_trades=[]
        if any(self._owned(s,verified_trades=verified_trades).values()) or any(o['symbol']==s['symbol'] for o in self.x.get('/fapi/v1/openOrders', {'symbol':s['symbol']})+self.x.get('/fapi/v1/openAlgoOrders', {'symbol':s['symbol']})):
            raise ValueError('Neutral temizliği henüz flat değil.')
        record_closed_trade_proof(s,verified_trades)
        s.update(active=False,status='CLOSED',phase='CLOSED');self.book.close_session(s,flat_verified=True,orders_terminal=True)
        self.service.show(s['plan_ref']['plan_id'],s['plan_ref']['version'])
        return {'state':'CLOSED','session_id':s['id'],'executed':execute,'reason':s.get('stop_reason')}

    def _drain_expired_entries(self,s):
        s.update(phase='DRAINING',stop_reason='Neutral giriş yetkisi gönderimden önce sona erdi.')
        self._save(s)
        return {'state':'NEUTRAL_DRAINING','session_id':s['id'],'executed':False}

    def _manage(self,sid,execute=False):
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired
        s=self._session(sid);self.x.sync_time();results=self._results(s);algos=self._algos(s)
        from agentrader.shared.restore_fence import review_required
        if review_required(self.store.path, self.store.db):
            amount = self._owned(s)
            # An absent intent in a backup cannot prove that an order was never sent.
            if (not any(amount.values()) and results and all(
                    order['status'] in NORMAL_TERMINAL and order.get('orderId')
                    for order in results.values())):
                return self._cleanup(dict(s, phase='STOPPING'), results, algos, None, None, False)
            return {'state': 'RESTORE_RECONCILIATION_REQUIRED', 'session_id': sid, 'executed': False}
        amounts = self._owned(s,results,algos)
        mark_data, exchange_info = read_many(self.x, (
            ('/fapi/v1/premiumIndex', {'symbol': s['symbol']}),
            ('/fapi/v1/exchangeInfo', None),
        ))
        observed_mark = self._strategy_mark(s, mark_data)
        mark, price = observed_mark.data, observed_mark.price
        info=next(i for i in exchange_info['symbols'] if i['symbol']==s['symbol'])
        if self.store.halt_reason() or self._global_stop_crossed(s, price):
            self._stop(s,'Neutral global stop/hesap durdurması.')
        if s['phase']=='ACTIVE' and (self.service.entry_deadline(self._scope(s), first=False).remaining()<=0 or
                self.store.db.execute('SELECT 1 FROM control WHERE name=?',('entry_revoked:'+s['entry_id'],)).fetchone()):
            s.update(phase='DRAINING',stop_reason='Neutral yeni giriş yetkisi sona erdi.');self._save(s)
        for cid,a in results.items():
            if reason := no_send_reason(a):
                if reason == 'AUTHORITY_EXPIRED' and s['phase'] == 'ACTIVE':
                    self._drain_expired_entries(s)
                continue
            if a['status']=='REJECTED' or a['status'] in ('CANCELED','EXPIRED','EXPIRED_IN_MATCH') and not self._cancelled_by_us('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':cid}):
                self._stop(s,'Neutral normal emir reddedildi veya kullanıcı/STP tarafından sonlandırıldı.')
        if s['phase']=='STOPPING':return self._cleanup(s,results,algos,mark,info,execute)
        if s['phase']=='DRAINING':
            opening={r['proposal']['params']['newClientOrderId'] for r in s['orders'] if r['kind']=='OPEN'}
            pending=[cid for cid,a in results.items() if cid in opening and a['status'] not in NORMAL_TERMINAL]
            if pending:
                if not execute:return {'state':'NEUTRAL_DRAIN_REQUIRED','session_id':sid,'executed':False}
                for cid in pending:self._cancel('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':cid})
                results=self._results(s)
                if any(results[c]['status'] not in NORMAL_TERMINAL for c in pending):raise ValueError('Neutral açıcı iptali terminal değil.')
                algos=self._algos(s);amounts=self._owned(s,results,algos)
        protection=self._ensure_protections(s,amounts,algos,mark,info,execute)
        if s['phase']=='STOPPING':return self._cleanup(s,results,self._algos(s),mark,info,execute)
        if protection is not None:return protection
        if s['phase']=='DRAINING' and not any(amounts.values()):
            self._stop(s,'Neutral boşaltılmış plan tamamlandı.');return self._cleanup(s,results,self._algos(s),mark,info,execute)
        for cid,a in results.items():
            if a['status'] not in NORMAL_TERMINAL and number(a['executedQty']):
                if not execute:return {'state':'NEUTRAL_PARTIAL_CANCEL_REQUIRED','session_id':sid,'executed':False}
                self._cancel('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':cid})
                if self.x.get('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':cid})['status'] not in NORMAL_TERMINAL:
                    raise ValueError('Neutral kısmi emir kalanı terminal değil.')
                return {'state':'NEUTRAL_PARTIAL_CANCELED','session_id':sid,'executed':True}
        slots=s['compiled']['slots'];cursor=s.get('cursor',0);actions=[]
        cells = CellOrders(s['orders'], results)
        active_orders = {cid: order for cid, order in results.items() if order['status'] not in NORMAL_TERMINAL}
        opening = {r['proposal']['params']['newClientOrderId'] for r in s['orders'] if r['kind'] == 'OPEN'}
        for slot in slots[cursor:]+slots[:cursor]:
            if cells.active(slot['index']):continue
            inventory=self._inventory(s,cells,slot['index']);kind='REDUCE' if inventory else 'OPEN'
            from agentrader.shared.mutation_deadline import monitor_entry_allowed
            if kind=='OPEN' and not monitor_entry_allowed():continue
            if kind=='OPEN' and (s['phase']!='ACTIVE' or not self._in_band(s, price)):continue
            q=str(inventory) if inventory else slot['quantity'];side=slot['position_side']
            params=self._params(s,kind,slot['index'],side,q,len(s['orders']))
            if kind=='OPEN' and not self._passive_open(params, price):continue
            conflicts=self._conflicts(params,active_orders)
            if conflicts:
                if kind!='REDUCE' or any(cid not in opening for cid in conflicts):continue
                actions.append(('CANCEL_CONFLICT',slot,side,q,conflicts))
            else:actions.append((kind,slot,side,q,[]))
        if actions:
            kind,slot,side,q,conflicts=next((a for a in actions if a[0] in ('REDUCE','CANCEL_CONFLICT')),actions[0])
            if kind=='CANCEL_CONFLICT':
                if not execute:return {'state':'NEUTRAL_CONFLICT_CANCEL_REQUIRED','session_id':sid,'executed':False}
                for cid in conflicts:
                    query={'symbol':s['symbol'],'origClientOrderId':cid};self._cancel('/fapi/v1/order',query)
                    if self.x.get('/fapi/v1/order',query)['status'] not in NORMAL_TERMINAL:
                        raise ValueError('Neutral kendi açıcı emriyle eşleşme iptal bariyeri terminal değil.')
                return {'state':'NEUTRAL_CONFLICT_CANCELED','session_id':sid,'executed':True}
            if not execute:return {'state':'NEUTRAL_ACTION_REQUIRED','kind':kind,'position_side':side,'cell':slot['index'],'session_id':sid,'executed':False}
            try:self._submit(s,kind,slot['index'],side,q,mark,info,amounts)
            except MutationDeadlineExpired:
                return self._drain_expired_entries(s)
            except EntryPriceDeferred:
                if s['phase'] == 'STOPPING':
                    return self._cleanup(s, self._results(s), self._algos(s), mark, info, True)
                return {'state': EntryPriceDeferred.reason, 'session_id': sid, 'executed': False}
            except MarketDataDeferred:
                raise
            except ValueError:
                self._stop(s,'Neutral gönderim öncesi yetki/risk/envanter denetimi yeni emri durdurdu.')
                return self._cleanup(s,self._results(s),self._algos(s),mark,info,True)
            except ExchangeError as exc:
                if exc.delivery_status not in ('NOT_SENT','REJECTED'):raise
                self._stop(s,'Neutral normal emir kesin reddedildi; kalan envanter kapatılmalı.')
                return self._cleanup(s,self._results(s),self._algos(s),mark,info,True)
            s['cursor']=(slot['index']+1)%len(slots)
            s['status']='PROTECTED' if any(amounts.values()) else 'RUNNING';self._save(s)
            self.service.outcome(s['plan_ref']['plan_id'],s['plan_ref']['version'],'MANAGING')
            current=self._results(s);current_algos=self._algos(s);current_amounts=self._owned(s,current,current_algos)
            if any(not no_send_reason(a) and (a['status']=='REJECTED' or a['status'] in ('CANCELED','EXPIRED','EXPIRED_IN_MATCH') and
                   not self._cancelled_by_us('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':cid}))
                   for cid,a in current.items()):
                self._stop(s,'Neutral gönderilen emir reddedildi veya STP/kullanıcı tarafından sonlandı.')
                return self._cleanup(s,current,current_algos,mark,info,True)
            protection=self._ensure_protections(s,current_amounts,current_algos,mark,info,True)
            if s['phase']=='STOPPING':return self._cleanup(s,current,self._algos(s),mark,info,True)
            if protection is not None:return protection
            return {'state':'NEUTRAL_ORDER_SUBMITTED','kind':kind,'position_side':side,'cell':slot['index'],'session_id':sid,'executed':True}
        s['status']='PROTECTED' if any(amounts.values()) else 'RUNNING';self._save(s)
        return {'state':'NEUTRAL_DRAINING' if s['phase']=='DRAINING' else 'NEUTRAL_RUNNING',
                'session_id':sid,'positions':{k:str(v) for k,v in amounts.items()},'executed':False}
