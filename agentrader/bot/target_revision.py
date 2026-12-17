"""Confirmed changes to a filled SINGLE session. The entry plan remains immutable."""
import json
import time
from decimal import Decimal, ROUND_CEILING, localcontext

from agentrader.bot.management import split_targets
from agentrader.bot.order_rules import validate_order, symbol_filters
from agentrader.bot.risk import number
from agentrader.bot.single_recovery import raw_order, definitely_unsent, intent_for
from agentrader.shared.records import digest, transaction
from agentrader.shared.errors import ExchangeError


def targets(session):
    revision = session.get('target_revision')
    return revision['targets'] if revision else session['plan']['targets']


def allocation(session, quantity, rules, *, native_final_only=False):
    revision = session.get('target_revision', {})
    offset = revision.get('completed', 0)
    rows = split_targets(revision.get('base_quantity', quantity), targets(session), rules,
                         native_final_only=native_final_only)
    for row in rows:
        row['index'] += offset
    return rows


def remaining(store, s, filled, info):
    """Only a contiguous prefix of fully filled target orders may be rebased."""
    filters = symbol_filters(info, 'REDUCE')
    rules = dict(lot=filters['LOT_SIZE'], market=filters.get('MARKET_LOT_SIZE', filters['LOT_SIZE']))
    stages = allocation(s, filled, rules)
    revision = s.get('target_revision', {})
    offset = revision.get('completed', 0)
    count = len(s['exits'])
    if not offset <= count < offset + len(stages):
        raise ValueError('Kalan hedef sırası doğrulanamadı.')
    closed = Decimal(0)
    for index, proposal in enumerate(s['exits'], 1):
        params = proposal['params']
        cid = params['newClientOrderId']
        saved = intent_for(store, proposal)
        result = json.loads(saved['response'] or 'null') if saved else None
        qty = number(params['quantity'])
        if (proposal.get('stage_index') != index or not result or saved['state'] != 'FILLED'
                or result.get('status') != 'FILLED' or result.get('clientOrderId') != cid
                or number(result['executedQty']) != qty or qty <= 0
                or (index > offset and number(stages[index-offset-1]['quantity']) != qty)):
            raise ValueError('Ara hedefin tam dolumu doğrulanamadı.')
        closed += qty
        if index == offset and number(filled)-closed != number(revision['base_quantity']):
            raise ValueError('Hedef sürümünün başlangıç miktarı değişti.')
    left = number(filled)-closed
    rows = stages[count-offset:]
    if left <= 0 or sum(number(r['quantity']) for r in rows) != left:
        raise ValueError('Açık miktar hedeflerle uyuşmuyor.')
    levels = targets(s) if count == offset else _shares(rows, left, rules)
    active = policy(s)
    after = active['break_even_after_target']
    if after:
        active = dict(active, break_even_after_target=max(0,after-count) or None)
    return dict(completed_targets=count, closed_quantity=str(closed), active_targets=levels,
                planned_targets=[r['price'] for r in levels], stop_policy=active)


def _shares(rows, left, rules):
    # Round cumulative shares up, then prove that lot flooring reproduces every quantity.
    with localcontext() as ctx:
        ctx.prec = 70
        for precision in ('1e-8','1e-24'):
            levels = []
            cumulative = prior = Decimal(0)
            for row in rows:
                cumulative += number(row['quantity'])
                share = (cumulative/left).quantize(Decimal(precision), rounding=ROUND_CEILING)
                levels.append(dict(price=row['price'], fraction=format((share-prior).normalize(), 'f')))
                prior = share
            check = split_targets(str(left), levels, rules, native_final_only=True)
            if check and all(number(a['quantity']) == number(b['quantity']) for a,b in zip(rows,check)):
                return levels
    raise ValueError('Kalan hedef payları doğrulanamadı.')


def policy(session, index=None):
    """Read the policy authorized when a particular stop transition began."""
    for revision in reversed(session.get('stop_policies',())):
        if index is None or revision['first_transition'] <= index:
            return revision['policy']
    original=session['plan']['management']
    return dict(break_even_after_target=original['break_even_after_target'], trailing=original.get('trailing'))


def set_policy(runner,s,requested,consent,deadline):
    if requested['break_even_after_target']:
        requested = dict(requested,break_even_after_target=requested['break_even_after_target']+len(s['exits']))
    if policy(s)['trailing'] != requested['trailing']:
        s.pop('trailing_state',None)
    history=s.setdefault('stop_policies',[])
    history.append(dict(first_transition=len(s.get('stop_transitions',())),policy=requested,consent=consent))
    _save(runner,s,deadline=deadline)
    return dict(state='STOP_POLICY_UPDATED',session_id=s['id'],policy=requested,revision=len(history))


def _binding(s):
    fields=[s['account_ref'],s['id'],s['plan_ref'],s.get('target_revision'),s.get('pending_target')]
    if s.get('stop_policies'):
        fields.append(s['stop_policies'])
    return digest(fields) if any(fields[3:]) else None


def verify(store, s):
    row = store.db.execute('SELECT value FROM control WHERE name=?',('target-revision:'+s['id'],)).fetchone()
    if (row[0] if row else None) != _binding(s):
        raise ValueError('Koruma sürümü onayla eşleşmedi.')
    for revision in (s.get('target_revision'), (s.get('pending_target') or {}).get('revision')):
        if revision and revision.get('completed'):
            if digest(s['exits'][:revision['completed']]) != revision['exit_digest']:
                raise ValueError('Tamamlanan hedef emirleri değişti.')


def _save(runner,s,*,canceled=None,deadline=None):
    with transaction(runner.store) as db:
        if canceled:
            runner._record_protection_cancellation(db,*canceled)
        if deadline:
            deadline.check()
        key = 'target-revision:'+s['id']
        binding=_binding(s)
        if binding:
            db.execute('INSERT OR REPLACE INTO control(name,value) VALUES(?,?)',(key,binding))
        else:
            db.execute('DELETE FROM control WHERE name=?',(key,))
        if db.execute('UPDATE managed_sessions SET body=? WHERE session_id=? AND active=1',
                      (json.dumps(s),s['id'])).rowcount != 1:
            raise ValueError('Hedef oturumu artık etkin değil.')


def _activate(runner,s,revision,*,canceled=None,deadline=None):
    s.pop('pending_target',None)
    s['target_revision']=revision
    _save(runner,s,canceled=canceled,deadline=deadline)
    return dict(state='TARGETS_UPDATED',session_id=s['id'],revision=revision['number'],
                targets=revision['targets'],executed=True)


def change(runner,s,requested,amount,mark,info,algos,consent,deadline,current):
    old = s['protections'][1]['params']
    revision = dict(number=s.get('target_revision',{}).get('number',0)+1,targets=requested,
                    consent=consent,client_id=old['clientAlgoId'])
    sign = 1 if amount>0 else -1
    if s['exits']:
        revision.update(completed=len(s['exits']),base_quantity=str(abs(amount)),exit_digest=digest(s['exits']))
    if any(sign*(number(rows[0]['price'])-mark.price)<=0 for rows in (requested,current)):
        raise ValueError('İlk hedefe ulaşıldı.')
    evidence={}
    source=runner._exposure(s,runner._entry(s),algos,evidence)
    if source.amount!=amount or source.reserved or source.reduction_blocker:
        raise ValueError('Hedef öncesinde miktar değişti.')
    mark.check()
    if number(old['triggerPrice'])==number(requested[-1]['price']):
        return _activate(runner,s,revision,deadline=deadline)
    revision['client_id']=runner._id(s,['target',consent])
    params=dict(old,clientAlgoId=revision['client_id'],triggerPrice=requested[-1]['price'])
    proposal=validate_order(params,info,s['plan']['position_mode'],'REDUCE',str(mark.price),
                            int(time.time()*1000)+getattr(runner.x,'offset_ms',0))
    s['pending_target']=dict(previous=old['clientAlgoId'],proposal=proposal,revision=revision,amount=str(amount))
    _save(runner,s,deadline=deadline)
    runner._post(s,proposal,normal_evidence=evidence,protection_evidence=algos,owned_amount=amount,deadline=deadline)
    return resume(runner,s,deadline=deadline)


def rejected(intent):
    if not intent or intent['state']!='REJECTED':
        return False
    evidence=json.loads(intent['response'] or 'null')
    return (isinstance(evidence,dict) and evidence.get('delivery_status')=='REJECTED'
            and type(evidence.get('code')) is int and set(evidence)=={'code','delivery_status'})


def _verify_rejection(runner,s,proposal):
    cid=proposal['params']['clientAlgoId']
    journal=runner._protection_journal(s)
    proof=journal.order(cid)
    if proof.get('ever_active') or proof.get('algo_id') or proof.get('unresolved'):
        raise ValueError('TP ret kanıtı çelişkili.')
    try:
        runner.x.get(proposal['path'],dict(clientAlgoId=cid))
    except ExchangeError as exc:
        if exc.code!=-2013:
            raise
        opened=runner.x.get('/fapi/v1/openAlgoOrders')
        if isinstance(opened,list) and all(isinstance(o,dict) and o.get('clientAlgoId')
                                           and o['clientAlgoId']!=cid for o in opened):
            return
    raise ValueError('Reddedilen TP borsada doğrulanamadı.')


def resume(runner,s,*,deadline=None):
    """Resolve by original identities. Never repeat a POST, including after a crash."""
    from agentrader.bot.position_commands import _protections
    pending=s['pending_target']
    proposal=pending['proposal']
    cid=proposal['params']['clientAlgoId']
    old=s['protections'][1]
    prior=pending['previous']
    if old['params']['clientAlgoId'] != prior:
        raise ValueError('Önceki TP kimliği değişti.')
    intent=runner.store.intent(cid)
    journal=runner._protection_journal(s)
    if not intent or definitely_unsent(intent) or rejected(intent):
        if rejected(intent):
            _verify_rejection(runner,s,proposal)
        else:
            runner._require_absent(s,proposal)
        s.pop('pending_target')
        _save(runner,s)
        return dict(state='REJECTED' if rejected(intent) else 'NOT_SENT',session_id=s['id'],executed=False)
    amount=number(pending['amount'])
    def read():
        algos=_protections(runner,s,include_native=True)
        if runner._owned(s,runner._entry(s),algos)!=amount:
            raise ValueError('Hedef devrinde pozisyon değişti.')
        runner._verify_close_protection(proposal,algos[cid])
        if journal.classify(amount,algos)!='PROTECTED':
            raise ValueError('Stop teyidi eksik.')
        return algos
    algos=read()
    runner.store.update(cid,'NEW',raw_order(algos[cid]))
    if algos[prior]['algoStatus']=='NEW':
        runner._verify_close_protection(old,algos[prior])
        runner._cancel(old['path'],dict(clientAlgoId=prior),session=s,reason='retire-target',deadline=deadline)
        algos=read()
    previous=algos[prior]
    if previous['algoStatus']!='CANCELED' or previous.get('actualOrderId') not in (None,'','0',0):
        raise ValueError('Önceki hedefin iptali doğrulanamadı.')
    runner._verify_current_protection(old,previous,retired=True)
    s['protections'][1]=proposal
    return _activate(runner,s,pending['revision'],canceled=(old,previous))
