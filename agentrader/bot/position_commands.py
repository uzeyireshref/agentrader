"""Explicit position actions with independent authority, risk and child identities."""
import json
import re
import time
from dataclasses import replace
from fractions import Fraction

from agentrader.shared.records import canonical, digest, transaction
from agentrader.shared.validation import positive, exact_fields, timestamp
from agentrader.bot.plans import plan_authority_proof
from agentrader.bot.risk import number,RiskLimits
from agentrader.bot.native_trailing import bound_session
from agentrader.bot.lot_rules import market_close_quantity, order_lots
from agentrader.bot.portfolio import exposure_payload
from agentrader.bot.single_recovery import OrderEvidence, broker_id
from agentrader.shared.errors import ExchangeError
from agentrader.shared.mutation_deadline import (MutationDeadline, MutationDeadlineExpired,
    check_execution_authority, command_deadline, execution_authority)

INCREASE='INCREASE_POSITION';REDUCE='REDUCE_POSITION';CLOSE='CLOSE_POSITION';REVERSE='REVERSE_POSITION'
OPERATIONS={INCREASE,REDUCE,CLOSE,REVERSE}
TERMINAL={'FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED'}


def risk_limits(value):
    exact_fields(value,' '.join(RiskLimits.__dataclass_fields__),'Pozisyon risk sınırları')
    values={}
    for key in RiskLimits.__dataclass_fields__:
        if key != 'max_age_seconds' and value[key] is None:
            values[key] = None
        elif key in ('max_positions','max_age_seconds'):
            if type(value[key]) is not int or value[key]<1:raise ValueError('Risk sayısı/yaşı pozitif tamsayı olmalı.')
            values[key]=value[key]
        else:values[key]=positive(value[key],'Risk sınırı')
    if values['max_age_seconds']>15:raise ValueError('Pozisyon görünümü en fazla 15 saniye olabilir.')
    return RiskLimits(**values)


def validate(operation,p):
    fields={INCREASE:'session_id quantity price_floor price_ceiling risk_limits',REDUCE:'session_id reduction',
            CLOSE:'session_id',REVERSE:'session_id next_plan_id next_version next_digest risk_limits'}
    exact_fields(p,fields[operation],'Pozisyon komutu')
    if not isinstance(p['session_id'],str) or not re.fullmatch('v2-[a-f0-9]{28}',p['session_id']):raise ValueError('SINGLE oturumu gerekli.')
    if operation==INCREASE:
        positive(p['quantity'],'Artış miktarı')
        if positive(p['price_floor'],'Alt fiyat')>positive(p['price_ceiling'],'Üst fiyat'):raise ValueError('Fiyat aralığı ters.')
    if operation==REDUCE:
        r=p['reduction'];exact_fields(r,'kind value','Azaltma')
        if r['kind'] not in ('QUANTITY','PERCENT'):raise ValueError('Azaltma miktar veya yüzde olmalı.')
        value=positive(r['value'],'Azaltma değeri')
        if r['kind']=='PERCENT' and value>100:raise ValueError('Azaltma yüzdesi en fazla 100 olabilir.')
    if operation in (INCREASE,REVERSE):risk_limits(p['risk_limits'])
    if operation==REVERSE:
        if (not isinstance(p['next_plan_id'],str) or not re.fullmatch('[A-Za-z0-9_-]{1,64}',p['next_plan_id']) or
                type(p['next_version']) is not int or p['next_version']<1 or
                not isinstance(p['next_digest'],str) or not re.fullmatch('[a-f0-9]{64}',p['next_digest'])):
            raise ValueError('Ters yön planının kimliği geçersiz.')


def next_plan(store,request,owner):
    from agentrader.bot.plans import validate_plan
    p=request['parameters'];row=store.db.execute('SELECT * FROM plan_versions WHERE plan_id=? AND version=?',
                                               (p['next_plan_id'],p['next_version'])).fetchone()
    if row is None:raise ValueError('Ters yön planı önceden oluşturulmalı.')
    plan=validate_plan(json.loads(row['body']))
    if (row['owner']!=owner or row['digest']!=p['next_digest'] or digest(plan)!=p['next_digest'] or
            plan['schema_version']!=2 or plan['execution']['strategy']!='SINGLE' or plan['entry']['condition']!='IMMEDIATE' or
            plan['symbol']!=request['scope']['symbol']):raise ValueError('Ters yön planı kapsamı uyuşmuyor.')
    return dict(row),plan


def _target_deadline(store,row,plan):
    proof=plan_authority_proof(store.db,row['plan_id'],row['version'],'plan')
    return MutationDeadline(timestamp(plan['expires_at']),proofs=(proof,))


def prepare(commands,request):
    p=request['parameters'];op=request['operation'];s=bound_session(commands.store,p['session_id'],commands.account_ref,commands.owner)
    if not s['active'] or s['symbol']!=request['scope']['symbol']:raise ValueError('Etkin sahip olunan aynı sembollü oturum gerekli.')
    from agentrader.bot.target_revision import targets, policy
    if s.get('pending_target') or (op == INCREASE and (s.get('target_revision') or len(targets(s)) != 1) or
            op == REDUCE and (len(targets(s)) > 1 or s.get('target_revision',{}).get('completed'))):
        raise ValueError('Bu pozisyon komutu kademeli hedeflerle kullanılamaz.')
    if op==INCREASE:
        sign=1 if s['plan']['direction']=='LONG' else -1
        in_protection=lambda value: (s['plan']['stop'] is None or sign*(number(value)-number(s['plan']['stop']))>0) and (not s['plan']['targets'] or sign*(number(s['plan']['targets'][0]['price'])-number(value))>0)
        if (s['status']!='PROTECTED' or s.get('stop_transitions') or policy(s)['trailing'] is not None or
                not s['prepared'].get('exposures') or
                not in_protection(p['price_floor']) or not in_protection(p['price_ceiling'])):
            raise ValueError('Artırma için tam Close-All koruması, ilk risk zarfı ve onaylı fiyat aralığı gerekli.')
    if op==REVERSE:
        if any(peer['id']!=s['id'] for peer in commands.store.sessions()):
            raise ValueError('İlk yön değiştirme adaptörü tek etkin oturum gerektirir.')
        row,plan=next_plan(commands.store,request,commands.owner)
        if (row['state'] not in ('PENDING_APPROVAL','PENDING_ACTIVATION') or _target_deadline(commands.store,row,plan).remaining()<=0 or
                plan['direction']==s['plan']['direction'] or plan['position_mode']!=s['plan']['position_mode'] or
                plan['execution']['leverage']!=s['plan']['execution']['leverage'] or
                plan['execution']['margin_mode']!=s['plan']['execution']['margin_mode']):
            raise ValueError('Ters plan karşı yönde, aynı hesap ayarlarında ve ayrı onay bekliyor olmalı.')
    return {'session_id':s['id'],'plan_digest':s['plan_ref']['digest']}


def session_actions(store,s,account_ref,owner):
    if not store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='position_actions'").fetchone():return []
    result=[]
    rows=store.db.execute('''SELECT a.*,c.body AS command_body,c.digest AS command_digest,c.owner,c.account_ref,c.operation
        FROM position_actions a JOIN exchange_commands c ON c.command_id=a.command_id WHERE c.owner=? AND c.account_ref=?''',(owner,account_ref))
    for row in rows:
        command=json.loads(row['command_body']);request=command['request']
        if request['parameters'].get('session_id')!=s['id']:continue
        body=json.loads(row['body'])
        if (digest(command)!=row['command_digest'] or digest(body)!=row['digest'] or body['command_digest']!=row['command_digest'] or
                command['position']!={'session_id':s['id'],'plan_digest':s['plan_ref']['digest']} or request['scope']['symbol']!=s['symbol']):
            raise ValueError('Pozisyon ek niyeti yetkili kapsamıyla uyuşmuyor.')
        operation=row['operation']
        validate(operation,request['parameters'])
        continuations=body.get('continuations',[])
        if 'continuations' in body and operation!=CLOSE:raise ValueError('Yalnız kapanış komutu birden fazla parça taşıyabilir.')
        if operation==CLOSE and 'continuations' not in body and number(body['proposal']['params']['quantity'])!=number(body['starting_quantity']):
            raise ValueError('Eski tam kapanış miktarı değişmiş.')
        previous=None
        for index,child in enumerate([body,*continuations]):
            starting=number(child['starting_quantity'])
            if previous is not None and starting>previous:
                raise ValueError('Kapanış parçası önceki doğrulanmış kalan miktarı aşıyor.')
            intent=_validate_child(store,s,row['command_id'],operation,request['parameters'],child,index)
            if intent['state']!='REJECTED':
                result.append({'command_id':row['command_id'],'operation':operation,
                               'proposal':child['proposal'],'exposure':child.get('exposure')})
            observed=json.loads(intent['response'] or 'null') or {}
            previous=starting-number(observed.get('executedQty',0))
            if index<len(continuations) and (intent['state'] not in TERMINAL or
                                            not 0<previous<starting):
                raise ValueError('Önceki kapanış parçasının terminal dolum kanıtı eksik.')
    return result


def _child_id(command_id,index):
    return 'agt-pos-'+digest(command_id if index==0 else [command_id,index])[:27]


def _validate_child(store,s,command_id,operation,p,child,index):
    params=child['proposal']['params']
    inc=operation==INCREASE
    side=('BUY' if s['plan']['direction']=='LONG' else 'SELL') if inc else ('SELL' if s['plan']['direction']=='LONG' else 'BUY')
    expected={'symbol':s['symbol'],'side':side,'positionSide':s['prepared']['entry']['params']['positionSide'],
              'type':'LIMIT' if inc else 'MARKET','quantity':params['quantity'],'newClientOrderId':_child_id(command_id,index)}
    if inc:expected.update(price=str(number(p['price_ceiling'] if side=='BUY' else p['price_floor'])),timeInForce='IOC')
    elif s['plan']['position_mode']=='one-way':expected['reduceOnly']='true'
    q,starting=number(params['quantity']),number(child['starting_quantity'])
    if params!=expected or q<=0:raise ValueError('Pozisyon alt emir parametreleri uyuşmuyor.')
    if inc and q!=number(p['quantity']):raise ValueError('Artış miktarı değişmiş.')
    if not inc and q>starting:raise ValueError('Azaltma başlangıç pozisyonunu aşıyor.')
    if operation==REVERSE and q!=starting:raise ValueError('Tam yön değişikliği miktarı değişmiş.')
    if operation==REDUCE:
        approved=number(p['reduction']['value'])
        if (p['reduction']['kind']=='QUANTITY' and q!=approved or
                p['reduction']['kind']=='PERCENT' and q>starting*approved/100):
            raise ValueError('Azaltma miktarı somut yetkiyi aşıyor.')
    if inc:
        from agentrader.bot.portfolio import Exposure
        expected_exposure=replace(Exposure(**s['prepared']['exposures'][0]),quantity=params['quantity'],
            entry=str(number(p['price_ceiling'] if side=='BUY' else p['price_floor'])),notional_price=str(number(p['price_ceiling'])))
        if child['exposure']!=exposure_payload(expected_exposure):raise ValueError('Artırma ek risk zarfı alt emirle uyuşmuyor.')
    intent=store.intent(params['newClientOrderId'])
    if intent is None:raise ValueError('Pozisyon alt niyeti eksik.')
    if intent['path']!='/fapi/v1/order' or json.loads(intent['params'])!=params:raise ValueError('Pozisyon gönderim günlüğü bozuk.')
    return intent


def extra_exposures(store,reservation_id,account_ref,owner):
    from agentrader.bot.portfolio import Exposure
    if not store.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='position_actions'").fetchone():return []
    if not store.db.execute('''SELECT 1 FROM position_actions a JOIN exchange_commands c ON c.command_id=a.command_id
        WHERE c.account_ref=? AND c.owner=? AND c.operation=? AND json_extract(c.body,'$.request.parameters.session_id')=?''',
        (account_ref,owner,INCREASE,reservation_id)).fetchone():return []
    if not store.db.execute('SELECT 1 FROM managed_sessions WHERE session_id=?',(reservation_id,)).fetchone():return []
    s=bound_session(store,reservation_id,account_ref,owner)
    result=[]
    for action in session_actions(store,s,account_ref,owner):
        if action['operation']!=INCREASE:continue
        exposure=Exposure(**action['exposure']);intent=store.intent(action['proposal']['params']['newClientOrderId'])
        observed=(json.loads(intent['response']) or {}) if intent['response'] else {}
        if number(observed.get('executedQty','0'))>0:
            actual=number(observed.get('avgPrice','0'))
            if actual<=0:raise ValueError('Ek risk için gerçek dolum fiyatı gerekli.')
            exposure=replace(exposure,notional_price=str(max(number(exposure.notional_price),actual)),
                entry=str(max(number(exposure.entry),actual) if exposure.direction=='LONG' else min(number(exposure.entry),actual)))
        result.append(exposure)
    return result


def read_order(exchange,store,params,owner,*,write=False):
    raw=exchange.get('/fapi/v1/order',{'symbol':params['symbol'],'origClientOrderId':params['newClientOrderId']})
    actual=OrderEvidence(raw, algo=False)
    if (not isinstance(actual,dict) or actual.get('clientOrderId')!=params['newClientOrderId'] or
            type(actual.get('orderId')) is not int or actual['orderId']<=0 or
            any(actual.get(k)!=params[k] for k in ('symbol','side','positionSide','type')) or
            number(actual.get('origQty'))!=number(params['quantity']) or
            not 0<=number(actual.get('executedQty'))<=number(params['quantity']) or
            actual.get('status') not in {'NEW','PARTIALLY_FILLED'}|TERMINAL or
            actual['status']=='FILLED' and number(actual['executedQty'])!=number(params['quantity']) or
            actual['status'] in ('NEW','REJECTED') and number(actual['executedQty'])!=0 or
            'reduceOnly' in params and str(actual.get('reduceOnly')).lower()!='true' or
            params['type']=='LIMIT' and (number(actual.get('price'))!=number(params['price']) or actual.get('timeInForce')!='IOC')):
        raise ValueError('Pozisyon alt emri kimlik/miktar kapsamı uyuşmuyor.')
    if number(actual['executedQty'])>0 and number(actual.get('avgPrice',0))<=0:raise ValueError('Pozisyon dolum fiyatı gerekli.')
    prior=store.intent(params['newClientOrderId']);previous=(json.loads(prior['response']) or {}) if prior and prior['response'] else {}
    if 'orderId' in previous and broker_id(previous, 'orderId') != actual['orderId']:
        raise ValueError('Pozisyon istemci kimliği yeniden kullanılmış.')
    if (number(actual['executedQty'])<number(previous.get('executedQty',0)) or
            previous.get('status') in TERMINAL and actual['status']!=previous['status']):
        raise ValueError('Pozisyon alt emrinin terminal/gerçekleşme kanıtı geriledi.')
    if write:
        from agentrader.bot.order_journal import OrderJournal
        journal=OrderJournal(store);journal.register(params['newClientOrderId'],owner,params['symbol'],params['side'],params['quantity'])
        observed=actual.get('updateTime',0)
        journal.observe(params['newClientOrderId'],digest(raw),status='EXPIRED' if actual['status']=='EXPIRED_IN_MATCH' else actual['status'],
                        cumulative_filled=actual['executedQty'],observed_ms=observed)
        store.update(params['newClientOrderId'],actual['status'],raw)
    return actual


def _context(commands,body,limits):
    from agentrader.bot.single_runner import SingleRunner
    from agentrader.bot.plans import PlanService
    s=bound_session(commands.store,body['position']['session_id'],commands.account_ref,commands.owner)
    if body['position']!={'session_id':s['id'],'plan_digest':s['plan_ref']['digest']}:raise ValueError('Pozisyon komutu plan bağı bozuk.')
    runner=SingleRunner(PlanService(commands.store,commands.owner),commands.x,limits)
    if body.get('request',{}).get('operation') in (CLOSE, REDUCE):
        runner.management_scope = 'symbol'
    return runner,s


def _verify_active(runner,sid,*,closing=False):
    session=runner._session(sid);entry=runner._entry(session)
    return abs(runner._owned(session,entry,_protections(runner,session,prove_unsent=closing)))


def _protections(runner,session,*,include_native=False,prove_unsent=False,details=None):
    from agentrader.bot.single_recovery import definitely_unsent, intent_for

    proposals=session['protections']+[t['proposal'] for t in session.get('stop_transitions',[])]
    if session.get('pending_target'):
        proposals.append(session['pending_target']['proposal'])
    retired = [t['proposal'] for t in session.get('restore_retired_protections',[])]
    retired_ids = {p['params']['clientAlgoId'] for p in retired}
    proposals += retired
    journal = runner._protection_journal(session)
    protections = {}
    for proposal in proposals:
        cid = proposal['params']['clientAlgoId']
        intent = intent_for(runner.store, proposal) if prove_unsent else runner.store.intent(cid)
        if prove_unsent and definitely_unsent(intent):
            evidence = journal.order(cid)
            if evidence and (evidence.get('delivery') != 'NOT_SENT'
                    or evidence.get('params') != proposal['params']
                    or any(evidence.get(key) for key in (
                        'algo_id', 'verified', 'ever_active', 'child_id', 'child_pending', 'unresolved', 'last'))):
                raise ValueError('SINGLE gönderilmeme kaydı koruma kanıtıyla çelişiyor.')
            if cid in retired_ids and evidence:
                # Both close-amount checks pass through _owned, whose account-wide
                # listing journals any retired identity that reappears.
                continue
            runner._require_absent(session,proposal, symbol_scoped=True)
        elif intent:
            detail = details[cid]() if details and cid in details else runner.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
            protections[cid] = journal.observe(proposal, detail, None)
    if include_native:
        from agentrader.bot.native_trailing import read, session_proposals
        for proposal in session_proposals(runner.store,session,runner.account_ref,runner.service.owner):
            params=proposal['params']
            protections[params['clientAlgoId']]=read(runner.x,runner.store,params,journal=journal)|{'type':params['type']}
    return protections


def _close_exposure(runner,s,entry,protections,*,allow_pending_entry=False):
    exposure = runner._exposure(s,entry,protections,{})
    if exposure.entry_open and not allow_pending_entry:
        raise ValueError('Kapanıştan önce mevcut normal emirler terminal olmalı.')
    if exposure.reduction_blocker:
        raise ValueError(exposure.reduction_blocker)
    if exposure.reserved and runner.store.unresolved_account_command():
        raise ValueError('Hesap komutu henüz uzlaştırılmadı.')
    return exposure


def _reverse_proposal(runner,s,amount,info,command_id):
    from agentrader.bot.order_rules import validate_order
    from agentrader.bot.preflight_errors import PreflightRejection
    from agentrader.bot.v2_preflight import fresh

    params={'symbol':s['symbol'],'side':'SELL' if s['plan']['direction']=='LONG' else 'BUY',
            'positionSide':s['prepared']['entry']['params']['positionSide'],'type':'MARKET',
            'quantity':str(amount),'newClientOrderId':_child_id(command_id,0)}
    if s['plan']['position_mode']=='one-way':params['reduceOnly']='true'
    mark=runner.x.get('/fapi/v1/premiumIndex',{'symbol':s['symbol']})
    now_ms=int(time.time()*1000)+getattr(runner.x,'offset_ms',0)
    fresh(mark,s['symbol'],now_ms,runner.limits.max_age_seconds)
    try:
        return validate_order(params,info,s['plan']['position_mode'],'REDUCE',mark['markPrice'],now_ms)
    except PreflightRejection as exc:
        if exc.reason=='LOT_SIZE_REJECTED':
            raise PreflightRejection('REVERSE_SOURCE_LOT_UNSUPPORTED',
                                     'Kaynak pozisyon güncel lotlarla tek MARKET emrinde kapatılamıyor.') from exc
        raise


def _reverse_source(runner,s,command_id):
    entry=runner._entry(s)
    protections=_protections(runner,s,include_native=True)
    source=_close_exposure(runner,s,entry,protections,allow_pending_entry=True)
    if source.reserved:
        raise ValueError('Yön değişiminden önce mevcut normal emirler terminal olmalı.')
    amount=abs(source.amount)
    if amount==0 and entry['status'] in TERMINAL:
        raise ValueError('Ters yöne çevrilecek sahip olunan pozisyon yok.')
    proposal=None
    if amount:
        info=next(i for i in runner.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol']==s['symbol'])
        proposal=_reverse_proposal(runner,s,amount,info,command_id)
    return entry,amount,proposal


def preview_reverse(commands,request,command_id):
    binding=prepare(commands,request)
    runner,s=_context(commands,{'position':binding},risk_limits(request['parameters']['risk_limits']))
    entry,amount,_=_reverse_source(runner,s,command_id)
    return {'position':binding,'source':{'source_quantity':str(amount),'entry_status':entry['status'],
                                        'close_type':'SINGLE_MARKET'}}


def _source_cancel_evidence(commands,body,runner,session,*,refresh=False):
    row=commands.store.db.execute('SELECT * FROM position_source_cancellations WHERE command_id=?',
                                  (body['command_id'],)).fetchone()
    if row is None:return None
    state=row['delivery_state']
    evidence={'delivery_state':state,'broker_order_id':row['broker_order_id'],'order_status':None}
    if state in ('NOT_SENT','REJECTED'):return evidence
    try:
        if refresh:
            order=runner._entry(session)
        elif state=='ACKNOWLEDGED':
            intent=commands.store.intent(session['entry_id'])
            order=json.loads(intent['response']) if intent and intent['response'] else {}
        else:
            return evidence
        if str(order.get('orderId'))!=row['broker_order_id']:return evidence
        evidence['order_status']=order.get('status')
    except (ValueError,ExchangeError):
        return evidence
    if refresh and evidence['order_status'] in TERMINAL:
        # A terminal original order resolves the need for another cancellation,
        # while the command-local record retains the actual delivery evidence.
        with commands.store.db:
            commands.store.db.execute("""UPDATE v2_cancellations SET state='TERMINAL_OBSERVED'
                WHERE command_id=? AND state IN ('SUBMITTING','UNKNOWN')""",(row['cancellation_id'],))
    return evidence


def reconcile_legacy_source_cancel(commands,body):
    """Observe an unlinked legacy source order without inferring DELETE delivery."""
    from agentrader.bot.cancel_commands import normalize
    session=bound_session(commands.store,body['position']['session_id'],commands.account_ref,commands.owner)
    if (body['position']!={'session_id':session['id'],'plan_digest':session['plan_ref']['digest']} or
            body['request']['parameters']['session_id']!=session['id'] or
            body['request']['scope']['symbol']!=session['symbol']):
        raise ValueError('Eski iptal oturum kapsamı uyuşmuyor.')
    if commands.store.db.execute('SELECT 1 FROM position_source_cancellations WHERE command_id=?',
                                 (body['command_id'],)).fetchone():
        return commands.show(body['command_id'])
    path='/fapi/v1/order'
    params={'symbol':session['symbol'],'origClientOrderId':session['entry_id']}
    encoded=json.dumps([path,params],sort_keys=True)
    cancellation_id=digest(encoded)
    binding=commands.store.db.execute('SELECT value FROM control WHERE name=?',
                                      ('cancel_account:'+cancellation_id,)).fetchone()
    if binding and binding['value']!=commands.account_ref:
        raise ValueError('İptal günlüğü farklı API anahtarına bağlı.')
    row=commands.store.db.execute('SELECT body,state FROM v2_cancellations WHERE command_id=?',
                                  (cancellation_id,)).fetchone()
    if not row or row['body']!=encoded or row['state'] not in ('SUBMITTING','UNKNOWN'):
        return commands.show(body['command_id'])
    intent=commands.store.intent(session['entry_id'])
    if not intent or intent['path']!=path:
        raise ValueError('Eski iptal giriş niyeti bulunamadı.')
    entry_params=json.loads(intent['params'])
    previous=json.loads(intent['response']) if intent['response'] else {}
    broker_id=previous.get('orderId')
    if entry_params!=session['prepared']['entry']['params'] or type(broker_id) is not int or broker_id<=0:
        raise ValueError('Eski iptal için kalıcı emir kimliği eksik.')
    order=commands.x.get(path,params)
    _,observed=normalize(order,'NORMAL')
    if (order.get('orderId')!=broker_id or order.get('clientOrderId')!=session['entry_id'] or
            any(order.get(k)!=entry_params[k] for k in ('symbol','side','positionSide','type')) or
            number(order.get('origQty'))!=number(entry_params['quantity'])):
        raise ValueError('Eski iptal borsa emir kanıtı uyuşmuyor.')
    if observed['terminal']:
        with transaction(commands.store) as db:
            db.execute("""UPDATE v2_cancellations SET state='TERMINAL_OBSERVED'
                WHERE command_id=? AND body=? AND state IN ('SUBMITTING','UNKNOWN')""",
                (cancellation_id,encoded))
    return commands.show(body['command_id'])


def _finish_without_position_order(commands,body,evidence,phase,state='NOT_SENT',*,details=None):
    result={'phase':phase,'automatic_resend':False}
    if details:result.update(details)
    if evidence is not None:
        result['source_cancel']=evidence
        if evidence['delivery_state']!='NOT_SENT':
            resolved=evidence['delivery_state']=='REJECTED' or evidence['order_status'] in TERMINAL
            state='FINAL_WITH_ERRORS' if resolved else 'UNKNOWN'
    return commands._finish(body['command_id'],state,result)


def run(commands,body,*,defer_close_cleanup=False):
    deadline=command_deadline(body)
    action=None
    ceiling=None
    while True:
        result=_run_child(commands,body,deadline,action,ceiling,defer_close_cleanup)
        if not isinstance(result,tuple):
            return result
        action,ceiling=result


def _run_child(commands,body,deadline,previous_action,ceiling,defer_close_cleanup):
    from agentrader.bot.order_rules import validate_order
    from agentrader.bot.order_send_guard import validate_before_send
    from agentrader.bot.close_status import close_status, read_open_protections, unresolved_closes
    from agentrader.bot.preflight_errors import PreflightRejection
    op=body['request']['operation'];p=body['request']['parameters'];limits=risk_limits(p['risk_limits']) if op in (INCREASE,REVERSE) else RiskLimits()
    target_deadline=None
    runner,s=_context(commands,body,limits)
    child_index=len(previous_action['continuations'])+1 if previous_action is not None else 0

    def stop(phase,details=None):
        if previous_action is not None:
            return reconcile(commands,body,interrupted=phase,details=details)
        evidence=_source_cancel_evidence(commands,body,runner,s)
        return _finish_without_position_order(commands,body,evidence,phase,details=details)

    try:
        if prepare(commands,body['request'])!=body['position']:raise ValueError('Pozisyon yetkisi gönderim öncesi değişti.')
        if op==REVERSE:
            row,plan=next_plan(commands.store,body['request'],commands.owner)
            target_deadline=_target_deadline(commands.store,row,plan)
        check_execution_authority(deadline,target_deadline)
        s=runner._session(s['id'])
        if op==REVERSE:
            entry,reverse_amount,reverse_proposal=_reverse_source(runner,s,body['command_id'])
            check_execution_authority(deadline,target_deadline)
        else:entry=runner._entry(s)
        reducing_open_entry = False
        if entry['status'] not in TERMINAL:
            broker_id=str(entry['orderId'])

            def record_source_cancel(db,cancellation_id,state):
                db.execute("""INSERT INTO position_source_cancellations VALUES (?,?,?,?)
                    ON CONFLICT(command_id) DO UPDATE SET delivery_state=excluded.delivery_state""",
                    (body['command_id'],cancellation_id,broker_id,state))

            with execution_authority(target_deadline):
                runner._cancel('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':s['entry_id']},
                               deadline=deadline,_on_state=record_source_cancel, session=s, reason='operator', command_id=body['command_id'])
            if op==REVERSE:entry,reverse_amount,reverse_proposal=_reverse_source(runner,s,body['command_id'])
            else:entry=runner._entry(s)
            if entry['status'] not in TERMINAL:
                from agentrader.bot.uncertainty import pending_entry_cancel
                reducing_open_entry = (op in (CLOSE, REDUCE) and number(entry['executedQty']) > 0
                                       and not commands.store.unresolved_account_command()
                                       and bool(pending_entry_cancel(commands.store, s, commands.account_ref)))
                if not reducing_open_entry:
                    raise ValueError('Başlangıç giriş kalanı terminal değil.')
        if op == REVERSE:
            amount = reverse_amount
        else:
            # A plain filled entry supplies a candidate lot only. The fresh ownership
            # proof below still has to match it before any intent can be recorded.
            candidate = (op==CLOSE and previous_action is None and entry['status']=='FILLED'
                    and not s['exits'] and s['status']=='PROTECTED'
                    and len(commands.store.sessions())>1
                    and not session_actions(commands.store,s,commands.account_ref,commands.owner))
            if not candidate:
                protections = _protections(runner,s,include_native=op in (CLOSE,REDUCE),prove_unsent=op==CLOSE)
            if candidate:
                source = None
                amount = number(entry['executedQty'])
            elif op in (CLOSE,REDUCE):
                source = _close_exposure(runner,s,entry,protections,allow_pending_entry=reducing_open_entry)
                amount = abs(source.amount)
                if source.reserved and not source.available:
                    return stop('PRECONDITION_FAILED', {'close_blocker':'CLOSE_ORDER_PENDING'})
            else:
                amount = abs(runner._owned(s,entry,protections))
        if ceiling is not None and amount>ceiling:raise ValueError('Kalan pozisyon kapanış yetkisi kapsamını aşıyor.')
        if op==CLOSE and ceiling is not None and amount==0:
            runner.manage(s['id'],True)
            return reconcile(commands,body)
        if amount<=0:raise ValueError('Değiştirilecek sahip olunan pozisyon yok.')
        if op!=REVERSE:
            info=next(x for x in commands.x.get('/fapi/v1/exchangeInfo')['symbols'] if x['symbol']==s['symbol'])
            filters={f['filterType']:f for f in info['filters']}
        q=(number(p['quantity']) if op==INCREASE else number(p['reduction']['value']) if op==REDUCE and p['reduction']['kind']=='QUANTITY' else
           order_lots(filters,market=True).floor(Fraction(amount)*Fraction(p['reduction']['value'])/100) if op==REDUCE else
           market_close_quantity(source.available if source else amount,info) if op==CLOSE else amount)
        if op==REDUCE and q>source.available:
            return stop('PRECONDITION_FAILED', {'close_blocker':'CLOSE_ORDER_PENDING'})
        if q<=0 or op!=INCREASE and q>amount:raise ValueError('Pozisyon miktarı sıfır veya kalan pozisyonu aşıyor.')
        side=('BUY' if s['plan']['direction']=='LONG' else 'SELL') if op==INCREASE else ('SELL' if s['plan']['direction']=='LONG' else 'BUY')
        params={'symbol':s['symbol'],'side':side,'positionSide':s['prepared']['entry']['params']['positionSide'],
                'type':'LIMIT' if op==INCREASE else 'MARKET','quantity':str(q),'newClientOrderId':_child_id(body['command_id'],child_index)}
        exposure=None
        if op==INCREASE:
            from agentrader.bot.cancel_timers import assert_entry_allowed
            assert_entry_allowed(commands.store,s['symbol'],commands.account_ref)
            from agentrader.bot.portfolio import Exposure
            from agentrader.bot.account_ownership import AccountOwnership
            from agentrader.bot.v2_preflight import collect_flat_snapshot
            if commands.store.halt_reason() or commands.store.unresolved_account_command():raise ValueError('Risk artışı durdurulmuş.')
            if runner.manage(s['id'],False).get('status')!='protected':raise ValueError('Artış öncesi etkin koruma gerekli.')
            params.update(price=str(number(p['price_ceiling'] if side=='BUY' else p['price_floor'])),timeInForce='IOC')
            snap=collect_flat_snapshot(commands.x,s['symbol'],limits,ownership=AccountOwnership(runner),allow_target_owned=True)
            mark=number(snap['mark']['markPrice'])
            if not number(p['price_floor'])<=mark<=number(p['price_ceiling']):raise ValueError('Artış fiyat aralığı geçersizleşti.')
            base=Exposure(**s['prepared']['exposures'][0]);exposure=replace(base,quantity=str(q),
                entry=str(number(p['price_ceiling'] if side=='BUY' else p['price_floor'])),notional_price=str(number(p['price_ceiling'])))
            runner.book.evaluate(snap,limits,exchange=commands.x,extra_exposures=[exposure])
        else:
            if s['plan']['position_mode']=='one-way':params['reduceOnly']='true'
        if op==REVERSE:
            if reverse_proposal is None or params!=reverse_proposal['params']:
                raise ValueError('Ters yön kaynak önkoşulu gönderimden önce değişti.')
            proposal=reverse_proposal
        elif op==INCREASE:
            mark=commands.x.get('/fapi/v1/premiumIndex',{'symbol':s['symbol']})
            proposal=validate_order(params,info,s['plan']['position_mode'],'OPEN',mark['markPrice'],int(time.time()*1000)+getattr(commands.x,'offset_ms',0))
        else:
            proposal=dict(method='POST',path='/fapi/v1/order',params=params,operation='REDUCE',execution_authorized=False)
        check_execution_authority(deadline,target_deadline)
        validate_before_send(commands.x,[proposal],s['plan']['position_mode'],limits.max_age_seconds,
                             prior_metadata=info if op==CLOSE else None)
        check_execution_authority(deadline,target_deadline)
        if op in (CLOSE,REDUCE,REVERSE):
            details = {} if op==CLOSE and candidate else None
            final = _close_exposure(runner,s,runner._entry(s,details),
                                    _protections(runner,s,include_native=True,prove_unsent=op==CLOSE,details=details),
                                    allow_pending_entry=reducing_open_entry)
            latest = abs(final.amount)
            if q > final.available:
                raise ValueError('Emir bekleyen azaltmaların dışındaki miktarı aşıyor.')
        else:
            latest = abs(runner._owned(s,runner._entry(s),protections))
        if latest<=0 or (op!=INCREASE and (q>latest or latest!=amount)):
            raise ValueError('Gönderim öncesi sahip olunan pozisyon değişti.')
        check_execution_authority(deadline,target_deadline)
    except MutationDeadlineExpired:
        return stop('EXPIRED_BEFORE_DELIVERY')
    except PreflightRejection as exc:
        if op==REVERSE:
            reason='REVERSE_SOURCE_LOT_UNSUPPORTED' if exc.reason=='LOT_SIZE_REJECTED' else exc.reason
            return stop('PRECONDITION_FAILED',{'close_blocker':reason})
        if op==CLOSE and exc.reason=='LOT_SIZE_REJECTED' and 'info' in locals():
            try:
                if source is None:
                    protections = _protections(runner,s,include_native=True,prove_unsent=True)
                if 'q' in locals():
                    info=next(i for i in commands.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol']==s['symbol'])
            except (ValueError,KeyError,StopIteration,ExchangeError):
                return stop('PRECONDITION_FAILED',{'close_blocker':'LOT_SIZE_REJECTED'})
            signed=amount if s['plan']['direction']=='LONG' else -amount
            status=close_status(s,s['prepared']['entry']['params']['positionSide'],signed,info,protections,runner.book.state(s['id']),
                                store=commands.store,open_algos=read_open_protections(commands.x,protections),owner=commands.owner,
                                exposure=source)
            if 'q' in locals() and not status['blocker']:
                status['blocker']='MARKET_LOT_CHANGED_BEFORE_DELIVERY'
            return stop('PRECONDITION_FAILED',{'close_status':[status]})
        return stop('PRECONDITION_FAILED')
    except (ValueError,ExchangeError) as exc:
        from agentrader.shared.error_records import capture_exception
        capture_exception(exc, 'PRECONDITION_FAILED')
        if op==CLOSE:
            from agentrader.shared.errors import LocalRateLimit
            from agentrader.shared.transport import RequestBudgetExpired
            try:
                pending=unresolved_closes(commands.store,s,commands.account_ref,commands.owner)
            except ValueError:
                pending=[]
            if pending:return stop('PRECONDITION_FAILED',{'close_status':pending})
            if isinstance(exc,(LocalRateLimit,RequestBudgetExpired)):
                reason='LOCAL_RATE_LIMIT' if isinstance(exc,LocalRateLimit) else 'REQUEST_BUDGET_PRE_DISPATCH'
                return stop('PRECONDITION_FAILED',{'reason':reason})
        return stop('PRECONDITION_FAILED')
    child={'starting_quantity':str(amount),'proposal':proposal,'exposure':exposure_payload(exposure) if exposure else None}
    action=({'command_digest':digest(body),**child} if previous_action is None else
            previous_action|{'continuations':[*previous_action['continuations'],child]})
    if op==CLOSE and previous_action is None:action['continuations']=[]
    try:
        with transaction(commands.store) as db:
            check_execution_authority(deadline,target_deadline)
            if previous_action is None:
                db.execute('INSERT INTO position_actions VALUES(?,?,?)',(body['command_id'],canonical(action),digest(action)))
            elif db.execute('UPDATE position_actions SET body=?,digest=? WHERE command_id=? AND digest=?',
                            (canonical(action),digest(action),body['command_id'],digest(previous_action))).rowcount!=1:
                raise ValueError('Kapanış parçalarının kalıcı kaydı değişti.')
            db.execute('INSERT INTO intents(client_id,path,params,state) VALUES(?,?,?,?)',(params['newClientOrderId'],'/fapi/v1/order',json.dumps(params),'SUBMITTING'))
    except MutationDeadlineExpired:
        return stop('EXPIRED_BEFORE_DELIVERY')
    if time.time()>=body['expires_at']:
        commands.store.update(params['newClientOrderId'],'REJECTED',{'delivery_status':'NOT_SENT'})
        return stop('EXPIRED_BEFORE_DELIVERY')
    try:
        with execution_authority(target_deadline):
            from agentrader.bot.single_action import SingleAction
            SingleAction(commands.store, s, 'POST', '/fapi/v1/order', params, 'operator',
                         final.available if op != INCREASE else q, limits, deadline=deadline,
                         command_id=body['command_id']).send(commands.x, 'POST', '/fapi/v1/order', params)
    except ExchangeError as exc:
        commands.store.update(params['newClientOrderId'],'REJECTED' if exc.delivery_status in ('NOT_SENT','REJECTED') else 'UNKNOWN',
                              {'code':exc.code,'delivery_status':exc.delivery_status})
        if exc.delivery_status=='NOT_SENT':
            phase='EXPIRED_BEFORE_DELIVERY' if isinstance(exc,MutationDeadlineExpired) else 'CHILD_NOT_SENT'
            return stop(phase)
        return reconcile(commands,body)
    try:
        actual=read_order(commands.x,commands.store,params,s['id'],write=True)
        if actual['status'] not in TERMINAL:
            if op in (CLOSE, REDUCE):
                return reconcile(commands,body)
            runner._cancel('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':params['newClientOrderId']},
                           session=s, reason='operator', command_id=body['command_id'])
            actual=read_order(commands.x,commands.store,params,s['id'],write=True)
            if actual['status'] not in TERMINAL:return reconcile(commands,body)
        if op==INCREASE and number(actual['executedQty'])>0 and not number(p['price_floor'])<=number(actual['avgPrice'])<=number(p['price_ceiling']):
            commands.store.halt('Pozisyon artışının gerçek dolum fiyatı somut aralık dışında; risk korunuyor.')
        if op==CLOSE and (q<amount or previous_action is not None):
            filled=number(actual['executedQty'])
            if not filled:
                return reconcile(commands,body)
            remaining=final.available-filled
            if remaining>0:
                return action,amount-filled
        elif (op==CLOSE and candidate and defer_close_cleanup and actual['status']=='FILLED'
              and number(actual['executedQty'])==q==amount and not commands.store.db.execute(
                  'SELECT 1 FROM control WHERE name=?',('bot_monitor_paused:'+s['id'],)).fetchone()):
            # The worker immediately monitors this session first, outside the sale deadline.
            return commands._finish(body['command_id'],'UNKNOWN',dict(phase='FULL_FILL',
                child_order_id=actual['orderId'],child_status=actual['status'],automatic_resend=False,
                filled_quantity=actual['executedQty'],requested_quantity=params['quantity']))
        outcome=runner.manage(s['id'],True)
        if op==REVERSE and outcome.get('state')=='CLOSED' and number(actual['executedQty'])==q:
            check_execution_authority(deadline,target_deadline)
            runner.service.authorize_position_command(p['next_plan_id'],p['next_version'],commands.owner,body['command_id'],
                                                      deadline=deadline)
            runner.open(p['next_plan_id'],p['next_version'],True,entry_deadline=deadline)
    except (ValueError,ExchangeError):pass
    return reconcile(commands,body)


def reconcile(commands,body,*,interrupted=None,details=None):
    p=body['request']['parameters'];op=body['request']['operation'];limits=risk_limits(p['risk_limits']) if op in (INCREASE,REVERSE) else RiskLimits()
    runner,s=_context(commands,body,limits)
    evidence=_source_cancel_evidence(commands,body,runner,s,refresh=True)
    row=commands.store.db.execute('SELECT * FROM position_actions WHERE command_id=?',(body['command_id'],)).fetchone()
    if row is None:return _finish_without_position_order(commands,body,evidence,'NO_CHILD_INTENT')
    # Validate the immutable child through the shared ownership adapter before lookup.
    session_actions(commands.store,s,commands.account_ref,commands.owner)
    action=json.loads(row['body'])
    children=[action,*action.get('continuations',[])]
    last=children[-1]
    params=last['proposal']['params']
    intent=commands.store.intent(params['newClientOrderId'])
    if intent['state']=='REJECTED':
        delivery=(json.loads(intent['response']) or {}).get('delivery_status') if intent['response'] else None
        if len(children)>1:
            interrupted=interrupted or ('CHILD_NOT_SENT' if delivery=='NOT_SENT' else 'CHILD_REJECTED')
            children.pop()
            params=children[-1]['proposal']['params']
        elif delivery=='NOT_SENT':
            return _finish_without_position_order(commands,body,evidence,'CHILD_NOT_SENT')
        else:
            return _finish_without_position_order(commands,body,evidence,'CHILD_REJECTED','REJECTED')
    try:
        actual=read_order(commands.x,commands.store,params,s['id'],write=True)
        state=runner.service.show(s['plan_ref']['plan_id'],s['plan_ref']['version'])['state']
        current = None
        if state == 'CLOSED':
            remaining = number(0)
        elif op == CLOSE:
            active = runner._session(s['id'])
            current = runner._exposure(active, runner._entry(active),
                _protections(runner, active, include_native=True, prove_unsent=True), {})
            remaining = abs(current.amount)
        else:
            remaining = _verify_active(runner,s['id'])
        result={'phase':'CHILD_PENDING','child_order_id':actual['orderId'],'child_status':actual['status'],
                'filled_quantity':actual['executedQty'],'requested_quantity':params['quantity'],'remaining_quantity':str(remaining),
                'source_plan_state':state,'automatic_resend':False}
        if details:result.update(details)
        if evidence is not None:result['source_cancel']=evidence
        done=actual['status'] in TERMINAL
        partitioned=op==CLOSE and number(action['proposal']['params']['quantity'])<number(action['starting_quantity'])
        if partitioned:
            filled=number(actual['executedQty'])
            for child in children[:-1]:
                recorded=commands.store.intent(child['proposal']['params']['newClientOrderId'])
                filled+=number(json.loads(recorded['response'])['executedQty'])
            result.update(filled_quantity=str(filled),requested_quantity=action['starting_quantity'],
                          close_parts=len(children))
        if done and current and current.reserved >= remaining > 0:
            # The child's outcome is known, but the session cannot close
            # until the other reductions settle. Keep the receipt reconcilable.
            result['phase']='OTHER_REDUCTION_PENDING'
            return commands._finish(body['command_id'],'UNKNOWN',result)
        if op==REVERSE:
            next_plan(commands.store,body['request'],commands.owner)
            next_row=runner.service.show(p['next_plan_id'],p['next_version'])
            result['next_plan_state']=next_row['state']
            result['next_session_id']=next_row['session_id']
            next_intent=commands.store.intent(next_row['action_id']) if next_row['action_id'] else None
            next_projection=commands.store.db.execute('SELECT * FROM order_projection WHERE client_id=?',(next_row['action_id'],)).fetchone() if next_row['action_id'] else None
            result['next_entry_state']=next_intent['state'] if next_intent else 'NOT_SUBMITTED'
            result['next_filled_quantity']=next_projection['filled'] if next_projection else '0'
            result['next_requested_quantity']=next_projection['quantity'] if next_projection else None
            if next_row['state']=='MANAGING':_verify_active(runner,next_row['session_id'])
            done=done and state=='CLOSED' and next_row['state'] in ('MANAGING','CLOSED') and number(result['next_filled_quantity'])>0
            result['phase']=('REVERSED_PARTIAL' if done and number(result['next_filled_quantity'])<number(result['next_requested_quantity']) else
                             'REVERSED' if done else 'OPEN_REJECTED' if result['next_entry_state']=='REJECTED' else
                             'SECOND_LEG_AUTHORITY_EXPIRED' if state=='CLOSED' and not next_intent and
                             (next_row['state']=='EXPIRED' or command_deadline(body).remaining()<=0) else 'CLOSE_OR_OPEN_INCOMPLETE')
        elif done:
            filled=number(result['filled_quantity'])
            result['phase']='NO_FILL' if not filled else 'FULL_FILL' if filled==number(result['requested_quantity']) else 'PARTIAL_FILL'
            done=(state=='CLOSED' if remaining==0 else state=='MANAGING')
            if op in (CLOSE, REDUCE) and not filled:
                return commands._finish(body['command_id'],'FINAL_WITH_ERRORS',result)
            if op in (CLOSE, REDUCE) and state != 'CLOSED':
                from agentrader.bot.uncertainty import pending_entry_cancel
                if pending_entry_cancel(commands.store, s, commands.account_ref):
                    result['phase']='REDUCED_ENTRY_PENDING'
                    done=op==REDUCE
                elif op==CLOSE and remaining and done:
                    result['phase']=interrupted or ('CLOSE_PARTITION_INCOMPLETE' if partitioned else 'POSITION_REMAINS')
                    return commands._finish(body['command_id'],'FINAL_WITH_ERRORS',result)
        if op==INCREASE and number(actual['executedQty'])>0:
            result['price_bound_violation']=not number(p['price_floor'])<=number(actual['avgPrice'])<=number(p['price_ceiling'])
            if result['price_bound_violation']:done=False;result['phase']='PRICE_BOUND_REVIEW'
        return commands._finish(body['command_id'],'APPLIED' if done else 'UNKNOWN',result)
    except (ValueError,ExchangeError):
        result={'phase':'UNRESOLVED_CHILD','automatic_resend':False}
        if evidence is not None:result['source_cancel']=evidence
        if op==CLOSE:
            from agentrader.bot.close_status import unresolved_closes
            pending=unresolved_closes(commands.store,s,commands.account_ref,commands.owner)
            if pending:result['close_status']=pending
        return commands._finish(body['command_id'],'UNKNOWN',result)
