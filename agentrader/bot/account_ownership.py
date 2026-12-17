"""Read-only, account-wide proof for distinct-symbol v2 sessions.

An order is owned only when both its immutable plan and durable intent match.
No prefix-based adoption, no mutation, and no same-symbol position splitting.
"""
import json
import time

from agentrader.bot.history import (TERMINAL_ORDER_STATES, checked_trades_after_protections, conditional_child,
                                   save_trade_checkpoints)
from agentrader.bot.order_revisions import effective_params
from agentrader.shared.records import digest
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.risk import number
from agentrader.bot.single_evidence import SingleProtectionEvidence, declared_protections
from agentrader.bot.single_recovery import (OrderEvidence, ProtectionEvidenceError, broker_id, definitely_unsent, raw_order,
                                            require_absent, verify_normal_views, verify_protection_views)

from agentrader.shared.errors import ExchangeError


def session_setting(session, rows):
    from agentrader.bot.v2_preflight import symbol_setting
    setting = symbol_setting(rows,session['symbol'],'PEER_SETTINGS_UNVERIFIED')
    expected = session['plan']['execution']
    if int(setting['leverage'])!=expected['leverage'] or setting['marginType']!=expected['margin_mode']:
        raise PreflightRejection('PEER_SETTINGS_UNVERIFIED','Oturum kaldıraç veya teminat modu doğrulanamadı.')
    return setting


def _normal_reduce_only_matches(params, reply):
    expected = str(params.get('reduceOnly', False)).lower()
    reported = str(reply.get('reduceOnly', False)).lower()
    if expected == reported:
        return True
    return ('reduceOnly' not in params and reported == 'true' and
            (params['positionSide'], params['side']) in (('LONG', 'SELL'), ('SHORT', 'BUY')))


def _remaining_open_fees(trades, position_side):
    quantity = fees = number(0)
    opening_side = 'BUY' if position_side == 'LONG' else 'SELL'
    for trade in sorted((t for t in trades if t['positionSide'] == position_side), key=lambda t: t['id']):
        filled = number(trade['qty'])
        if trade['side'] == opening_side:
            quantity += filled
            if trade.get('commissionAsset') == 'USDT':
                fees += max(number(0), number(trade.get('commission', 0)))
        else:
            if not 0 < filled <= quantity:
                raise ValueError('Neutral azaltma doğrulanmış taraf miktarını aşıyor.')
            fees = fees * (quantity - filled) / quantity
            quantity -= filled
    return fees


class PositionQuantityMismatch(PreflightRejection):
    def __init__(self):
        super().__init__('POSITION_QUANTITY_MISMATCH', 'Pozisyon miktarı oturumun gerçekleşme kayıtlarıyla uyuşmuyor.')


class AccountOwnership:
    def __init__(self,runner,exclude_session=None,session_views=None):
        self.runner=runner
        self.store,self.x=runner.store,runner.x
        self.exclude_session=exclude_session
        self.session_views=session_views or {}

    def verify(self,*,positions=None,normal=None,algos=None,account_positions=None,verified_trades=None,
               closing_session=None, operator_orders=(), neutral_evidence=None, snapshot_mode=None, snapshot_settings=None,
               filled_entry=None, protection_details=None, strategy_marks=None, action_details=None, managed_session=None):
        observed_trades={}
        checkpoints=[]
        terminal_intents=[]
        started=time.time()
        from agentrader.bot.single_runner import SingleRunner
        from agentrader.bot.grid_runner import GridRunner
        from agentrader.bot.neutral_runner import NeutralGridRunner
        from agentrader.bot.v2_preflight import read_many, read_results, single_details
        sessions=[s for s in self.store.sessions() if s['id']!=self.exclude_session]
        peers = set()
        if len(sessions)>1 and self.session_views:
            target, = self.session_views.values()
            # A paused grid must still prove its own fills after an entry cancel race.
            if target['phase'] in ('STOPPING','DRAINING') or (target['phase']=='ACTIVE' and self.store.halt_reason()
                    and self.store.db.execute('SELECT 1 FROM control WHERE name=?',
                                              ('bot_monitor_paused:'+target['id'],)).fetchone()):
                from agentrader.shared.restore_fence import review_required
                if not review_required(self.store.path,self.store.db):
                    managed_session = target
        if managed_session is not None:
            # Skip only distinct, locally bound peers. Unassigned symbols remain visible.
            peers = {s['symbol'] for s in sessions if s['id'] != managed_session['id']}
            if (len(peers)!=len(sessions)-1 or managed_session['symbol'] in peers
                    or any(s.get('account_ref')!=self.runner.account_ref or s['symbol']!=s['plan']['symbol'] or
                           s.get('engine') not in ('v2','grid-v2','neutral-v2') for s in sessions)):
                raise ValueError('Yönetilen hesap veya sembol sahipliği belirsiz.')
            sessions = [s for s in sessions if s['id']==managed_session['id']]
            if len(sessions)!=1 or sessions[0]['symbol']!=managed_session['symbol']:
                raise ValueError('Yönetilen oturum kimliği değişti.')
            if filled_entry and self.runner.management_scope=='symbol':
                peers.clear()
        symbols=set();expected={}
        proofs=[];normal_map={};algo_map={};child_ids=set();isolated={};opening_fees={}
        funded_candidates = {}
        stopless_limits = {}
        single_symbols = {s['symbol'] for s in sessions if s['engine'] == 'v2'}
        from agentrader.bot.native_trailing import read as read_native, session_proposals

        def read_algos():
            nonlocal algos
            if algos is None:
                algos = self.x.get('/fapi/v1/openAlgoOrders')
            return algos

        if single_symbols:
            opened = read_algos()
            failure = None
            for session in sessions:
                if session['engine'] != 'v2' or session['account_ref'] != self.runner.account_ref:
                    continue
                proposals = [*declared_protections(session),
                             *session_proposals(self.store, session, self.runner.account_ref,
                                                self.runner.service.owner)]
                try:
                    SingleProtectionEvidence(self.store, session).inspect_listing(proposals, opened)
                except ProtectionEvidenceError as error:
                    failure = failure or error
            if failure is not None:
                raise failure
        scoped = []
        groups = []
        listed = {o.get('clientAlgoId') for o in opened if isinstance(o,dict)} if single_symbols else set()
        # Only this session's details corroborated by the later account listing.
        confirmed = {cid:raw_order(a) for cid,a in (protection_details or {}).items()
                     if cid in listed and a.get('algoStatus')=='NEW'}
        for s in sessions:
            if (s.get('engine') not in ('v2','grid-v2','neutral-v2') or s.get('account_ref')!=self.runner.account_ref
                    or s['symbol'] in symbols):
                raise ValueError('Çoklu oturum için aynı hesapta, farklı sembollü v2 sahipliği gerekli.')
            symbols.add(s['symbol'])
            peer={'v2':SingleRunner,'grid-v2':GridRunner,'neutral-v2':NeutralGridRunner}[s['engine']](self.runner.service,self.x,self.runner.limits)
            s=peer._session(s['id'])
            if s['id'] in self.session_views:
                s=self.session_views[s['id']]
                peer._scope(s)
            if snapshot_mode is None:
                mode_row, settings = read_many(self.x, (('/fapi/v1/accountConfig', None),
                                                        ('/fapi/v1/symbolConfig', {'symbol':s['symbol']})))
                snapshot_mode = mode_row.get('dualSidePosition')
            elif snapshot_settings is not None:
                settings = snapshot_settings
            else:
                settings = self.x.get('/fapi/v1/symbolConfig', {'symbol':s['symbol']})
            if snapshot_mode is not (s['plan']['position_mode']=='hedge'):
                raise PreflightRejection('PEER_SETTINGS_UNVERIFIED','Eş oturum hesap modu/kaldıraç/teminat ayarı değişti.')
            setting = session_setting(s,settings)
            # Legacy sessions remain manageable alone; they are never silently
            # assigned an invented risk envelope to admit another live session.
            exposures=s['prepared'].get('exposures') if s['engine']=='v2' else s['compiled']['exposures']
            if not exposures:
                raise ValueError('Eş oturumun risk rezervi planla uyuşmuyor; eski kayıt kendiliğinden devralınmaz.')
            reservation = peer.book.assert_binding(s['id'],self.runner.service.owner,s['plan_ref']['digest'],exposures)
            scoped.append((s,peer,setting,reservation,exposures))
            if (s['engine']=='v2' and s['status'] in ('PROTECTED','MANAGING_WITHOUT_STOP') and not s['exits']
                    and closing_session is None and (account_positions is not None or filled_entry)):
                needed = listed - confirmed.keys() if filled_entry and s['id']==filled_entry[0] else listed
                groups.append((s,[p['params']['clientAlgoId'] for p in s['protections']
                                  if p['params']['clientAlgoId'] in needed]))
        entries = self.runner.monitor_entries if filled_entry and groups else None
        sequence = self.x.mutation_sequence if entries is not None else None
        pending_reads = single_details(self.x,groups,filled_entry,entries=entries)
        for s,peer,setting,reservation,exposures in scoped:
            proposals=([s['prepared']['entry']]+s['exits'] if s['engine']=='v2' else
                       [r['proposal'] for r in s['orders']])
            from agentrader.bot.position_commands import session_actions,INCREASE
            changes=session_actions(self.store,s,self.runner.account_ref,self.runner.service.owner)
            proposals=proposals+[a['proposal'] for a in changes]
            own_orders={};own_algos={};own_brokers=set();broker_sides={};children=[]
            closing = s['id'] == closing_session
            external = bool(operator_orders and closing)
            known_orders, known_algos = {}, {}
            if filled_entry and s['id']==filled_entry[0]:
                known_algos = confirmed
                known_orders = {cid:raw_order(order) for cid,order in (action_details or {}).items()
                                if order['status']=='FILLED'}
            if s['engine'] == 'neutral-v2' and not external and neutral_evidence and s['id'] == neutral_evidence[0]:
                _, known_orders, known_algos = neutral_evidence
            single_exits = {}
            if s['engine'] == 'v2':
                observed, _ = peer._exit_orders(s)
                single_exits = {p['params']['newClientOrderId']: observed.get(p['params']['newClientOrderId'])
                                for p in s['exits']}
                if (s['id'],None) in pending_reads:
                    known_orders[s['entry_id']] = pending_reads[s['id'],None]()
            for proposal in proposals:
                p=proposal['params'];cid=p['newClientOrderId'];saved=self.store.intent(cid)
                if cid in single_exits and single_exits[cid] is None:
                    continue
                if saved is None:
                    if external:
                        raise ValueError('RESTORE_ORDER_INTENT_MISSING')
                    continue
                if saved['path']!=proposal['path'] or json.loads(saved['params'])!=p:
                    raise ValueError('Eş oturum emir niyeti planla uyuşmuyor.')
                if saved['state']=='REJECTED' and cid not in single_exits:
                    if external and (json.loads(saved['response'] or 'null') or {}).get('delivery_status') != 'NOT_SENT':
                        raise ValueError('RESTORE_ORDER_DELIVERY_UNPROVEN')
                    continue
                effective=effective_params(self.store,cid)
                if cid in single_exits:
                    actual = single_exits[cid]
                elif (filled_entry and s['id']==filled_entry[0] and cid==s['entry_id']
                      and filled_entry[1]['status'] in TERMINAL_ORDER_STATES):
                    actual = raw_order(filled_entry[1])
                elif cid in known_orders:
                    actual = known_orders[cid]
                elif s['engine'] in ('grid-v2','neutral-v2') and saved['state']=='FILLED' and saved.get('response'):
                    actual=json.loads(saved['response'])
                    if actual.get('status')!='FILLED' or number(actual.get('executedQty',0))!=number(effective['quantity']):
                        raise ValueError('Eş grid tam gerçekleşme kaydı uyuşmuyor.')
                else:
                    actual=self.x.get('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':cid})
                if s['engine'] == 'v2' and cid not in single_exits:
                    actual = OrderEvidence(actual, algo=False)
                if (any(actual.get(k)!=effective[k] for k in ('symbol','side','positionSide','type')) or
                        actual.get('clientOrderId')!=cid or
                        type(actual.get('orderId'))is not int or actual['orderId']<0 or
                        number(actual['origQty'])!=number(effective['quantity']) or
                        not _normal_reduce_only_matches(effective, actual) or
                        (effective['type']=='LIMIT' and ('price' in effective and number(actual.get('price',0))!=number(effective['price']) or
                                                        actual.get('timeInForce')!=effective['timeInForce']))):
                    raise ValueError('Eş oturum normal emir kimliği/miktarı uyuşmuyor.')
                if 'priceMatch' in effective:
                    from agentrader.bot.entry_options import price_in_scope
                    if actual.get('priceMatch')!=effective['priceMatch'] or not price_in_scope(s['plan'],actual.get('price',0)):
                        raise ValueError('Eş oturum eşlenen fiyat kapsamı uyuşmuyor.')
                for field in ('selfTradePreventionMode','goodTillDate'):
                    if field in effective and actual.get(field)!=effective[field]:raise ValueError('Eş oturum emir seçeneği uyuşmuyor.')
                filled=number(actual['executedQty']);quantity=number(actual['origQty']);status=actual.get('status')
                if (status not in ('NEW','PARTIALLY_FILLED','FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED','PENDING_CANCEL')
                        or not 0<=filled<=quantity or (status=='FILLED' and filled!=quantity) or (status=='REJECTED' and filled)):
                    raise ValueError('Eş oturum normal emir durumu/gerçekleşmesi geçersiz.')
                previous=(json.loads(saved['response']) or {}) if saved.get('response') else {}
                if isinstance(actual, OrderEvidence) and 'orderId' in previous:
                    previous['orderId'] = broker_id(previous, 'orderId')
                if previous.get('orderId') is not None and str(previous['orderId']) != str(actual['orderId']):
                    raise ValueError('Eş oturum istemci kimliği başka borsa emrinde kullanılmış.')
                bid=str(actual['orderId'])
                if bid in own_brokers:raise ValueError('Aynı sembolde tekrarlanan borsa emir kimliği.')
                if external:
                    if status not in TERMINAL_ORDER_STATES:
                        raise ValueError('RESTORE_OWNED_ORDER_NOT_TERMINAL')
                    terminal_intents.append((cid, status, raw_order(actual)))
                own_orders[cid]=actual;own_brokers.add(bid);broker_sides[bid]=actual['positionSide']
            journal = SingleProtectionEvidence(self.store, s) if s['engine'] == 'v2' else None
            retired = [item['proposal'] for item in s.get('restore_retired_protections', [])]
            pending = [s['pending_target']['proposal']] if s.get('pending_target') else []
            for proposal in s['protections']+retired+pending+[t['proposal'] for t in s.get('stop_transitions',[])]:
                p=proposal['params'];cid=p['clientAlgoId'];saved=self.store.intent(cid)
                if saved is None:
                    if external and any(o.get('clientAlgoId') == cid for o in read_algos()):
                        raise ValueError('RESTORE_ALGO_INTENT_MISSING')
                    continue
                if saved['path']!=proposal['path'] or json.loads(saved['params'])!=p:
                    raise ValueError('Eş oturum koşullu niyeti planla uyuşmuyor.')
                if saved['state']=='REJECTED':
                    if s['engine'] == 'v2' and definitely_unsent(saved):
                        require_absent(self.store, self.x, proposal, journal=journal)
                        continue
                    evidence = json.loads(saved['response'] or 'null') or {}
                    if s['engine'] == 'v2' and 'algoId' not in evidence:
                        raise ValueError('RESTORE_ALGO_DELIVERY_UNPROVEN')
                    if external and s['engine'] != 'v2' and evidence.get('delivery_status') != 'NOT_SENT':
                        raise ValueError('RESTORE_ALGO_DELIVERY_UNPROVEN')
                    if s['engine'] != 'v2':
                        continue
                try:
                    actual = (pending_reads[s['id'],cid]() if (s['id'],cid) in pending_reads else
                              known_algos[cid] if cid in known_algos else
                              self.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid}))
                except ExchangeError as error:
                    if journal is not None and error.code == -2013:
                        journal.observe(proposal, None, read_algos)
                    raise
                if journal is not None:
                    def check_child(parent):
                        child = conditional_child(peer, parent, terminal=closing)
                        if child is not None:
                            children.append(child)

                    actual = journal.observe(proposal, actual, read_algos, child_check=check_child)
                    if external:
                        if actual['algoStatus'] not in ('CANCELED','EXPIRED','FINISHED','REJECTED'):
                            raise ValueError('RESTORE_OWNED_ALGO_NOT_TERMINAL')
                        terminal_intents.append((cid, actual['algoStatus'], raw_order(actual)))
                    own_algos[cid] = actual
                    continue
                if s['engine']=='neutral-v2' and proposal.get('retired_flat') and (
                        actual.get('algoStatus') not in ('CANCELED','EXPIRED') or actual.get('actualOrderId') not in (None,'','0',0)):
                    raise ValueError('Neutral emekli koruma sahipliği/durumu uyuşmuyor.')
                if (any(actual.get(k)!=p[k] for k in ('clientAlgoId','symbol','side','positionSide')) or
                        actual.get('orderType',actual.get('type'))!=p['type'] or
                        actual.get('workingType')!=p['workingType'] or
                        number(actual.get('triggerPrice',0))!=number(p['triggerPrice']) or
                        str(actual.get('closePosition',False)).lower()!=str(p.get('closePosition',False)).lower() or
                        ('quantity' in p and number(actual.get('quantity',0))!=number(p['quantity'])) or
                        ('reduceOnly' in p and str(actual.get('reduceOnly')).lower()!=str(p['reduceOnly']).lower())):
                    raise ValueError('Eş oturum koşullu emir kimliği uyuşmuyor.')
                previous=json.loads(saved['response']) if saved.get('response') else {}
                if isinstance(actual, OrderEvidence) and 'algoId' in previous:
                    previous['algoId'] = broker_id(previous, 'algoId')
                if previous.get('algoId') is not None and previous['algoId'] != actual.get('algoId'):
                    raise ValueError('Eş oturum koşullu istemci kimliği yeniden kullanılmış.')
                if external:
                    if actual.get('algoStatus') not in ('CANCELED','EXPIRED','FINISHED','REJECTED'):
                        raise ValueError('RESTORE_OWNED_ALGO_NOT_TERMINAL')
                    terminal_intents.append((cid, actual['algoStatus'], raw_order(actual)))
                own_algos[cid]=actual
                child=conditional_child(peer,actual,terminal=closing)
                if child is not None:children.append(child)
            if s['engine'] == 'v2':
                normal_map.update({(s['symbol'], row['clientOrderId']): row for row in children})
            for proposal in session_proposals(self.store,s,self.runner.account_ref,self.runner.service.owner):
                p = proposal['params']
                actual = read_native(self.x, self.store, p, journal=journal)
                own_algos[p['clientAlgoId']] = actual
                child=actual['child']
                if child is None and closing:
                    conditional_child(peer,actual,terminal=True)
                elif child is not None:
                    if closing and child['status'] not in TERMINAL_ORDER_STATES:
                        raise ValueError('Trailing alt emir terminal değil; kapanış kanıtı oluşturulamaz.')
                    children.append(child)
            for child in children:
                bid=str(child['orderId'])
                own_brokers.add(bid);child_ids.add((s['symbol'],bid));broker_sides[bid]=child['positionSide']
            additional = list(operator_orders) if external else []
            trades, checkpoint = checked_trades_after_protections(peer, s, [*own_orders.values(), *children, *additional], own_algos, closing=closing)
            if external:
                from agentrader.bot.restore_close import verify_operator_fills
                external_ids = {order['orderId'] for order in additional}
                verify_operator_fills(trades, external_ids)
                broker_sides.update((str(order['orderId']), order['positionSide']) for order in additional)
            checkpoints.append(checkpoint)
            if verified_trades is not None:observed_trades[s['id']]=trades
            signed=lambda rows:sum((number(t['qty'])*(1 if t['side']=='BUY' else -1) for t in rows),number(0))
            if s['engine']=='neutral-v2':
                if any(t.get('positionSide') not in ('LONG','SHORT') or
                       broker_sides[str(t['orderId'])]!=t['positionSide'] for t in trades):
                    raise ValueError('Neutral gerçekleşme LONG/SHORT sahipliği uyuşmuyor.')
                amounts={ps:signed(t for t in trades if t['positionSide']==ps) for ps in ('LONG','SHORT')}
            else:
                ps='BOTH' if s['plan']['position_mode']=='one-way' else s['plan']['direction']
                amounts={ps:signed(trades)}
            for ps,amount in amounts.items():
                direction=ps if ps!='BOTH' else s['plan']['direction']
                sign=1 if direction=='LONG' else -1
                capacity=(number(s['prepared']['quantity']) if s['engine']=='v2' else
                          sum((number(c['quantity']) for c in s['compiled']['slots']
                               if s['engine']!='neutral-v2' or c['position_side']==ps),number(0)))
                capacity+=sum((number(own_orders[a['proposal']['params']['newClientOrderId']]['executedQty']) for a in changes
                               if a['operation']==INCREASE and a['proposal']['params']['newClientOrderId'] in own_orders),number(0))
                if amount*sign<0 or abs(amount)>capacity:
                    raise ValueError('Eş oturum envanteri onaylanan taraf zarfını aşıyor.')
                expected[s['symbol'],ps]=amount
                if s['plan']['execution']['margin_mode']=='ISOLATED':
                    isolated[s['symbol'],ps]=s['plan']['execution']['leverage']
                    if amount and neutral_evidence is not None and s['id']==neutral_evidence[0] and s['engine']=='neutral-v2':
                        opening_fees[s['symbol'],ps] = _remaining_open_fees(trades, ps)
                protected=False
                for proposal in (() if journal is not None else s['protections'] + [t['proposal'] for t in s.get('stop_transitions', [])]):
                    p=proposal['params'];a=own_algos.get(p['clientAlgoId'])
                    if (a is None or p['positionSide']!=ps or p['type']!='STOP_MARKET' or a.get('algoStatus')!='NEW' or
                            a.get('workingType')!='MARK_PRICE' or number(a.get('triggerPrice',0))!=number(p['triggerPrice'])):
                        continue
                    close=str(p.get('closePosition')).lower()=='true'
                    if close and str(a.get('closePosition')).lower()=='true':protected=True
                    elif (number(a.get('quantity',0))>=abs(amount) and
                          (ps!='BOTH' or str(a.get('reduceOnly')).lower()=='true')):protected=True
                proofs.append({'session_id':s['id'],'symbol':s['symbol'],'position_side':ps,
                               'amount':str(amount),'protected':not amount or protected})
                if s['engine']!='v2':
                    continue
                entry = own_orders.get(s['entry_id'])
                if not entry:
                    continue
                terminal = entry['status'] in TERMINAL_ORDER_STATES
                # Only admission needs to match an open remainder against its reservation.
                filled = number(entry['executedQty'])
                if entry['type'] == 'LIMIT' and (terminal or account_positions is not None):
                    recorded = peer.journal.get(s['entry_id'])
                    if recorded['terminal'] and not terminal:
                        raise PreflightRejection('SESSION_ENTRY_CONFLICT','Eş giriş terminal kaydı açık emirle çelişiyor.')
                    if not terminal and filled < number(recorded['filled']):
                        continue  # No margin offset on a regressing fill.
                    if terminal and filled > number(recorded['filled']):
                        peer._journal_entry(s, entry)
                if abs(amount)!=filled or changes or s['exits']:
                    continue
                mode = setting['marginType']
                auto = setting.get('isAutoAddMargin')
                if mode=='ISOLATED' and auto is not False and auto!='false':
                    if amount and account_positions is not None and s['plan']['stop'] is None:
                        raise PreflightRejection('SESSION_STOP_DISABLED','Stopsuz eşte otomatik teminat eklemenin kapalı olduğu doğrulanamadı.')
                    continue
                if s['plan']['stop'] is None and mode=='ISOLATED':
                    if (terminal and filled and reservation=='COMMITTED' and len(exposures)==1
                            and exposures[0]['stop'] is None and exposures[0]['margin_mode']==mode
                            and exposures[0]['leverage']==isolated[s['symbol'],ps]
                            and number(exposures[0]['quantity'])==capacity):
                        leg=exposures[0]
                        stopless_limits[s['symbol'],ps] = filled * number(leg.get('notional_price') or leg['entry'])
                    continue
                if account_positions is None or not isinstance(self.runner, SingleRunner):
                    continue
                pending = entry['status'] == ('PARTIALLY_FILLED' if filled else 'NEW')
                full = entry['status']=='FILLED' and filled==capacity
                partial = mode=='CROSSED' and entry['type']=='LIMIT' and filled < number(entry['origQty']) == capacity
                if not full and not (partial and (pending or (terminal and filled))):
                    continue
                funded_candidates[s['id']] = (mode, sign*capacity if pending else amount,
                                              s['entry_id'] if pending else None)
            normal_map.update({(s['symbol'],cid):o for cid,o in own_orders.items()})
            algo_map.update({(s['symbol'],cid):a for cid,a in own_algos.items()})
        if neutral_evidence is not None and positions is None and normal is None and algos is None:
            positions, normal, algos = read_many(self.x, (('/fapi/v3/positionRisk', None),
                                                         ('/fapi/v1/openOrders', None), ('/fapi/v1/openAlgoOrders', None)))
        positions=self.x.get('/fapi/v3/positionRisk') if positions is None else positions
        if peers:
            positions = [row for row in positions if row['symbol'] not in peers]
        actual={}
        stopless_wallets={}
        for p in positions:
            key=(p['symbol'],p['positionSide']);q=number(p['positionAmt'])
            if key in actual:raise ValueError('Tekrarlanan hesap pozisyon kaydı.')
            actual[key]=q
            if key in expected and q != expected[key]:
                raise PositionQuantityMismatch()
            if q and key in isolated:
                entry=number(p.get('entryPrice',0));wallet=number(p.get('isolatedWallet',0))
                # A stopless plan reserves its entire isolated principal. Never credit it as free cash.
                if (key in stopless_limits and entry>0 and 0<wallet*isolated[key]<=stopless_limits[key]
                        and p.get('marginAsset')=='USDT' and p.get('unRealizedProfit') is not None
                        and 0<(maintenance:=number(p.get('maintMargin',0)))<number(p.get('positionInitialMargin',0))
                        and number(p.get('openOrderInitialMargin',-1))==0
                        and wallet+number(p['unRealizedProfit'])>maintenance):
                    stopless_wallets[key]=wallet
                elif entry<=0 or wallet<=0 or wallet+opening_fees.get(key,0)<abs(q)*entry/isolated[key]:
                    if key in stopless_limits:
                        raise PreflightRejection('SESSION_STOP_DISABLED','Stopsuz izole pozisyon teminatı doğrulanamadı.')
                    raise ValueError('Eş izole pozisyonun gerçek cüzdanı başlangıç teminatını karşılamıyor.')
            if q and key not in expected:
                raise PreflightRejection('POSITION_OWNERSHIP_UNVERIFIED','Hesapta yabancı veya eşleşmeyen pozisyon var.')
        if any(q and key not in actual for key,q in expected.items()):
            raise PositionQuantityMismatch()
        if account_positions is not None:
            account_map={}
            for p in account_positions:
                key=(p['symbol'],p['positionSide'])
                if key in account_map:raise ValueError('Hesap görünümünde tekrarlanan pozisyon kaydı.')
                account_map[key]=number(p['positionAmt'])
                if key in stopless_wallets and stopless_wallets[key]!=number(p.get('isolatedWallet',0)):
                    del stopless_wallets[key]
                if account_map[key]!=actual.get(key,number(0)):
                    raise ValueError('Hesap ve pozisyon görünümü uyuşmuyor.')
            if any(q and account_map.get(key,number(0))!=q for key,q in actual.items()):
                raise ValueError('Hesap görünümü sahip olunan pozisyonları eksik gösteriyor.')
        if normal is None:
            if strategy_marks is not None:
                opened, mark = read_results(self.x, (('/fapi/v1/openOrders',None),
                    ('/fapi/v1/premiumIndex',{'symbol':filled_entry[1]['symbol']})))
                normal = opened()
                strategy_marks.append(mark)
            else:
                normal = self.x.get('/fapi/v1/openOrders')
        algos = read_algos()
        if peers:
            normal = [row for row in normal if row['symbol'] not in peers]
            algos = [row for row in algos if row['symbol'] not in peers]
        for session in sessions:
            if session['engine'] == 'v2':
                symbol = session['symbol']
                verify_normal_views({cid: row for (sym, cid), row in normal_map.items() if sym == symbol},
                                    (o for o in normal if o['symbol'] == symbol))
                details = {cid: row for (sym, cid), row in algo_map.items() if sym == symbol
                           and row.get('orderType', row.get('type')) in ('STOP_MARKET', 'TAKE_PROFIT_MARKET')}
                listed = [o for o in algos if o['symbol'] == symbol]
                journal = SingleProtectionEvidence(self.store, session)
                verify_protection_views(details, listed)
                for proof in proofs:
                    if proof['session_id'] == session['id']:
                        amount = number(proof['amount'])
                        if amount:
                            status = journal.classify(amount, details)
                            proof['protected'] = status == 'PROTECTED'
                            if status == 'MANAGING_WITHOUT_STOP':
                                proof['stop_disabled'] = True
                                proof['isolated_risk_reserved'] = (symbol,proof['position_side']) in stopless_wallets
        for o in normal:
            owned=normal_map.get((o['symbol'],o['clientOrderId']))
            if owned is not None:
                if o['symbol'] in single_symbols:
                    o = OrderEvidence(o, algo=False)
                if (str(o.get('orderId'))!=str(owned['orderId']) or
                        owned['status'] not in ('NEW','PARTIALLY_FILLED','PENDING_CANCEL')):
                    raise PreflightRejection('ORDER_OWNERSHIP_UNVERIFIED','Açık normal emir sahipliğinin borsa kimliği/durumu uyuşmuyor.')
            elif (o['symbol'],str(o.get('orderId'))) not in child_ids:
                raise PreflightRejection('ORDER_OWNERSHIP_UNVERIFIED','Hesapta sahiplenilemeyen açık normal emir var.')
        for o in algos:
            owned=algo_map.get((o['symbol'],o['clientAlgoId']))
            if isinstance(owned, OrderEvidence):
                o = OrderEvidence(o, algo=True)
            if (owned is None or owned.get('algoStatus')!='NEW' or
                    (owned.get('algoId') is not None and o.get('algoId')!=owned['algoId'])):
                raise PreflightRejection('ALGO_OWNERSHIP_UNVERIFIED','Hesapta sahiplenilemeyen açık koşullu emir var.')
        if not 0<=time.time()-started<=self.runner.limits.max_age_seconds:
            raise ValueError('Ortak hesap sahipliği görünümü toplanırken eskidi.')
        if not operator_orders:
            save_trade_checkpoints(self.store.db, checkpoints)
        if verified_trades is not None:verified_trades.update(observed_trades)
        # Only fully reconciled terminal entries can be shared within this monitor turn.
        if entries is not None and sequence == self.x.mutation_sequence:
            for s,_ in groups:
                order = normal_map.get((s['symbol'],s['entry_id']))
                if order and order['status'] in TERMINAL_ORDER_STATES:
                    entries[sequence,s['id'],s['symbol'],s['entry_id']] = raw_order(order)
        return {'sessions':proofs,'funded_candidates':funded_candidates,
                'positions':expected,'digest':digest(proofs),
                **({'terminal_intents':terminal_intents,'checkpoints':checkpoints} if operator_orders else {})}
