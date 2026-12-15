"""Retire resting entries during a monitor halt without resuming the strategy."""
import json

from agentrader.shared.records import digest
from agentrader.bot.order_revisions import effective_params
from agentrader.bot.risk import number
from agentrader.bot.single_recovery import bind_protection, intent_for, verify_normal_views, verify_protection_views
from agentrader.bot.uncertainty import pending_entry_cancel, uncertain_financial
from agentrader.shared.locking import mutation_lock
from agentrader.shared.restore_fence import require_reviewed


def manage_halted_risk(runner, session):
    """Drain entries and reassess exposure even if the broker won the cancel race."""
    store = runner.store
    with mutation_lock(store.path):
        session = store.active_session(session['id'])
        if session is None or not store.halt_reason():
            return
        sid = session['id']
        pause = store.db.execute("SELECT value FROM control WHERE name=?", ('bot_monitor_paused:'+sid,)).fetchone()
        if not pause:
            return
        if store.db.execute("SELECT 1 FROM control WHERE name=?", ('terminal_recovery_halt:'+sid,)).fetchone():
            return
        require_reviewed(store)
        if store.unresolved_account_command():
            return
        if session['engine'] == 'v2' and session['status'] == 'PROTECTED':
            # Explicit manual pause on an already filled entry has no resting
            # quantity to withdraw. Keep the normal strategy monitor suspended.
            try:
                reason = json.loads(pause[0])
            except (ValueError, TypeError):
                reason = None
            if isinstance(reason, dict) and reason.get('reason') == 'manual':
                intent = intent_for(store, session['prepared']['entry'])
                if intent and intent['state'] == 'FILLED':
                    return
        # The prior worker may have paused between dispatch and the next
        # observation. Only the exact entry cancellation may remain uncertain.
        entry = runner.observe_uncertain_entry(session) if session['engine'] == 'v2' else None
        pending = pending_entry_cancel(store, session, runner.account_ref) if entry else None
        if pending:
            if number(entry['executedQty']) and not uncertain_financial(store, except_cancel=pending):
                return runner._manage(sid, True, protection_only=True)
            return
        was_uncertain = uncertain_financial(store)
        if was_uncertain and session['engine']=='v2' and session['status']=='PROTECTED':
            # A fully filled close can be waiting solely for this paused session
            # to prove flatness. Never exempt an unknown child or another command.
            from agentrader.bot.position_commands import CLOSE, session_actions
            actions = session_actions(store, session, runner.account_ref, runner.service.owner)
            if len(actions)==1 and actions[0]['operation']==CLOSE:
                child = intent_for(store, actions[0]['proposal'])
                source = intent_for(store, session['prepared']['entry'])
                if (child and source and child['state']==source['state']=='FILLED' and
                        number(actions[0]['proposal']['params']['quantity'])==number(session['prepared']['entry']['params']['quantity']) and
                        not uncertain_financial(store, settling_close=actions[0]['command_id'])):
                    return runner._manage(sid, True, protection_only=True)
        cancel_halted_entries(runner, session)
        if was_uncertain or uncertain_financial(store):
            return
        if session['engine'] == 'v2':
            entry = runner._entry(session)
            if number(entry['executedQty']) and entry['status'] in ('FILLED','EXPIRED','EXPIRED_IN_MATCH','CANCELED'):
                return runner._manage(sid, True, protection_only=True)
            return
        results = runner._results(session)
        algos = runner._algos(session)
        if session['engine'] == 'grid-v2':
            exposure = {session['plan']['direction'] if session['plan']['position_mode']=='hedge' else 'BOTH':
                        runner._owned_grid(session, results, algos)}
        else:
            exposure = runner._owned(session, results, algos)
        verify_protection_views(algos, runner.x.get('/fapi/v1/openAlgoOrders', {'symbol':session['symbol']}))
        protected = set()
        for proposal in session['protections']:
            params = proposal['params']
            if params['type'] != 'STOP_MARKET' or proposal.get('retired_flat'):
                continue
            cid = params['clientAlgoId']
            actual = algos.get(cid)
            if actual and actual['algoStatus'] == 'NEW':
                intent = intent_for(store, proposal)
                bind_protection(actual, params, json.loads(intent['response']))
                if str(params.get('closePosition')).lower() == 'true':
                    protected.add(params['positionSide'])
        if session['phase'] == 'STOPPING' or any(q and side not in protected for side,q in exposure.items()):
            # Both ladder runners enter STOPPING on HALT before their cell dispatch.
            return runner.manage(sid, execute=True)


def cancel_halted_entries(runner, session):
    store = runner.store
    with mutation_lock(store.path):
        if (not store.halt_reason() or store.db.execute("SELECT 1 FROM control WHERE name=?",
                ('terminal_recovery_halt:'+session['id'],)).fetchone()):
            return
        require_reviewed(store)
        uncertain = uncertain_financial(store)
        runner._scope(session)
        single = session['engine'] == 'v2'
        if single:
            proposals = [session['prepared']['entry']]
        else:
            proposals = []
            for index, row in enumerate(session['orders']):
                if row['kind'] != 'OPEN':
                    continue
                proposal = row['proposal']
                if session['engine'] == 'grid-v2':
                    expected = runner._id(session, ['grid', index])
                    if proposal['params']['newClientOrderId'] != expected:
                        raise ValueError('Grid aÃ§Ä±cÄ± kimliÄŸi oturuma baÄŸlÄ± deÄŸil.')
                proposals.append(proposal)
        candidates = {}
        for proposal in proposals:
            p = proposal['params']
            if p['type'] != 'LIMIT':
                continue
            cid = p['newClientOrderId']
            intent = intent_for(store, proposal)
            if not intent or intent['state'] not in ('NEW','PARTIALLY_FILLED','FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH'):
                continue
            if not uncertain and intent['state'] not in ('NEW','PARTIALLY_FILLED'):
                continue
            previous = json.loads(intent['response'] or '{}')
            side = p['positionSide'] if session['engine']=='neutral-v2' else session['plan']['direction']
            position_side = side if session['plan']['position_mode']=='hedge' else 'BOTH'
            if (proposal['path'] != '/fapi/v1/order' or p['symbol'] != session['symbol']
                    or side not in ('LONG','SHORT') or p['side'] != ('BUY' if side=='LONG' else 'SELL')
                    or p['positionSide'] != position_side
                    or p.get('reduceOnly') not in (None,False,'false')
                    or type(previous.get('orderId')) is not int or previous['orderId'] <= 0
                    or previous.get('clientOrderId') != cid):
                raise ValueError('HALT aÃ§Ä±cÄ± teslim kimliÄŸi doÄŸrulanamadÄ±.')
            candidates[cid] = (effective_params(store,cid),previous['orderId'])
        if not candidates:
            return
        opened = runner.x.get('/fapi/v1/openOrders',{'symbol':session['symbol']})
        listed_ids = {row['clientOrderId'] for row in opened}
        for cid, (p, identity) in candidates.items():
            query = {'symbol':session['symbol'],'orderId':identity}
            body = json.dumps(['/fapi/v1/order',query], sort_keys=True)
            key = digest(body)
            pending = store.db.execute("""SELECT 1 FROM v2_cancellations c JOIN control b
                ON b.name='cancel_account:'||c.command_id
                WHERE c.command_id=? AND c.body=? AND b.value=? AND c.state IN ('UNKNOWN','SUBMITTING')""",
                (key,body,runner.account_ref)).fetchone()
            if not pending and (uncertain or cid not in listed_ids):
                continue
            actual = runner.x.get('/fapi/v1/order',query)
            if (actual.get('orderId') != identity or actual.get('clientOrderId') != cid
                    or any(actual.get(k)!=p[k] for k in ('symbol','side','positionSide','type'))
                    or number(actual['origQty'])!=number(p['quantity'])
                    or ('price' in p and number(actual['price'])!=number(p['price']))):
                raise ValueError('HALT aÃ§Ä±cÄ± broker kimliÄŸi doÄŸrulanamadÄ±.')
            verify_normal_views({cid:actual},opened)
            if pending:
                if actual['status'] in ('CANCELED','EXPIRED','EXPIRED_IN_MATCH','FILLED'):
                    with store.db:
                        store.db.execute("""UPDATE v2_cancellations SET state='TERMINAL_OBSERVED'
                            WHERE command_id=? AND state IN ('UNKNOWN','SUBMITTING')""",(key,))
                continue
            runner._cancel('/fapi/v1/order',query,session=session if single else None)
            terminal = runner.x.get('/fapi/v1/order',query)
            if (terminal.get('clientOrderId')!=cid or terminal.get('orderId')!=identity
                    or terminal.get('status') not in ('CANCELED','EXPIRED','EXPIRED_IN_MATCH','FILLED')):
                raise ValueError('HALT aÃ§Ä±cÄ± iptali terminal kanÄ±t bekliyor.')
