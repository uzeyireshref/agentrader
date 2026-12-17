"""Account-bound durable risk envelopes. Fills never release a grid's refill budget."""
import json
import time
from dataclasses import replace
from contextlib import nullcontext

from agentrader.shared.records import canonical, digest, transaction
from agentrader.bot.portfolio import Exposure, evaluate_portfolio, exposure_payload
from agentrader.bot.risk import number


class ReservationBook:
    def __init__(self, store, account_ref, clock=None):
        if not isinstance(account_ref, str) or not account_ref:
            raise ValueError('Teminat rezervi için hesap kimliği gerekli.')
        self.store, self.account_ref = store, account_ref
        self.clock = time.time if clock is None else clock
        with store.db:
            store.db.execute('''CREATE TABLE IF NOT EXISTS risk_reservations (
                reservation_id TEXT PRIMARY KEY, account_ref TEXT NOT NULL,
                body TEXT NOT NULL, digest TEXT NOT NULL, state TEXT NOT NULL)''')
            store.db.execute('''CREATE TABLE IF NOT EXISTS single_reservation_caps (
                reservation_id TEXT PRIMARY KEY,body TEXT NOT NULL,digest TEXT NOT NULL)''')

    def _effective_exposures(self,db,row,saved):
        exposures=[Exposure(**e) for e in saved['exposures']]
        from agentrader.bot.position_commands import extra_exposures
        extras=extra_exposures(self.store,row['reservation_id'],self.account_ref,saved['owner'])
        cap=db.execute('SELECT * FROM single_reservation_caps WHERE reservation_id=?',(row['reservation_id'],)).fetchone()
        if cap is None:return exposures+extras
        proof=json.loads(cap['body'])
        projection=db.execute('SELECT * FROM order_projection WHERE client_id=?',(proof['client_id'],)).fetchone()
        if (digest(proof)!=cap['digest'] or proof['plan_digest']!=saved['plan_digest'] or len(exposures)!=1 or
                projection is None or projection['owner']!=row['reservation_id'] or projection['symbol']!=exposures[0].symbol or
                projection['side']!=('BUY' if exposures[0].direction=='LONG' else 'SELL') or
                projection['status'] not in ('FILLED','CANCELED','EXPIRED','REJECTED') or
                number(projection['quantity'])!=number(exposures[0].quantity) or
                not 0<=number(projection['filled'])<=number(projection['quantity'])):
            raise ValueError('SINGLE terminal miktar rezervi kanıtı uyuşmuyor.')
        # A later cumulative fill can only enlarge this cap, never free risk.
        quantity=max(number(proof['confirmed_filled']),number(projection['filled']))
        if not 0<quantity<=number(exposures[0].quantity):raise ValueError('SINGLE gerçekleşme rezervi geçersiz.')
        return [replace(exposures[0],quantity=str(quantity))]+extras

    def cap_single_terminal(self,session,entry):
        """Release only the terminal, unfilled SINGLE remainder after protection."""
        if (session.get('engine')!='v2' or session['plan']['execution']['strategy']!='SINGLE' or
                session.get('status')!='PROTECTED' or entry['status'] not in ('FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH') or
                not 0<number(entry['executedQty'])<=number(session['prepared']['quantity'])):
            raise ValueError('SINGLE kalan rezervi için terminal giriş ve doğrulanmış koruma gerekli.')
        self.assert_binding(session['id'],self.store.db.execute("SELECT value FROM control WHERE name='plan_owner'").fetchone()[0],
                            session['plan_ref']['digest'],session['prepared']['exposures'])
        proof={'client_id':session['entry_id'],'plan_digest':session['plan_ref']['digest'],'confirmed_filled':entry['executedQty']}
        with transaction(self.store) as db:
            row=db.execute('SELECT * FROM risk_reservations WHERE reservation_id=?',(session['id'],)).fetchone()
            old=db.execute('SELECT * FROM single_reservation_caps WHERE reservation_id=?',(session['id'],)).fetchone()
            if old:
                saved=json.loads(old['body'])
                if digest(saved)!=old['digest'] or saved['client_id']!=proof['client_id']:raise ValueError('SINGLE rezerv sınırı kimliği bozuk.')
                proof['confirmed_filled']=str(max(number(saved['confirmed_filled']),number(proof['confirmed_filled'])))
            db.execute('INSERT OR REPLACE INTO single_reservation_caps VALUES(?,?,?)',(session['id'],canonical(proof),digest(proof)))
            self._effective_exposures(db,row,json.loads(row['body']))

    def _combined(self, db, snapshot, extra, *, reserving=False):
        """Match posted principal only to its own committed exposure."""
        combined = list(extra)
        keys = {(e.symbol,e.direction) for e in combined}
        funded = snapshot.get('funded_peers', {})
        # Cross free balance already includes unrealized gains. Never match them as principal.
        overlap = -sum((number(profit) for *_,profit in funded.values()),number(0))
        for row in db.execute("SELECT * FROM risk_reservations WHERE account_ref=? AND state!='RELEASED'",(self.account_ref,)):
            body = json.loads(row['body'])
            if digest(body)!=row['digest']:
                raise ValueError('Portföy risk rezervi özeti uyuşmuyor.')
            legs = self._effective_exposures(db,row,body)
            if reserving and any((e.symbol,e.direction) in keys for e in legs):
                raise ValueError('Aynı pozisyonun tamamı tek risk zarfında ayrılmalı; basamaklar ayrı rezervlerle geçilemez.')
            combined.extend(legs)
            evidence = funded.get(row['reservation_id'])
            if evidence and row['state']=='COMMITTED' and len(legs)==1:
                mode, symbol, signed, posted, _ = evidence
                e = legs[0]
                if mode==e.margin_mode and symbol==e.symbol and number(signed)==number(e.quantity)*(1 if e.direction=='LONG' else -1):
                    overlap += min(number(posted), number(e.quantity)*number(e.notional_price or e.entry)/e.leverage)
        # evaluate_portfolio charges every leg and fee, then deducts all isolated
        # margin before allocating the remainder to cross positions.
        capacity = number(snapshot['collateral'])
        return combined, capacity + overlap if overlap > 0 else capacity

    def reserve(self, reservation_id, owner, plan_digest, exposures, snapshot, limits,*,_db=None):
        if not all(isinstance(v, str) and v for v in (reservation_id, owner, plan_digest)):
            raise ValueError('Rezervasyon kimliği, sahibi ve plan özeti gerekli.')
        body = {'owner': owner, 'plan_digest': plan_digest,
                'exposures': [exposure_payload(e) for e in exposures]}
        empty=(snapshot.get('flat_verified') is True or
               (snapshot.get('target_flat_verified') is True and snapshot.get('ownership_verified') is True))
        if not body['exposures'] or not empty:
            raise ValueError('İlk risk rezervi için doğrulanmış boş hesap görünümü gerekli.')
        if _db is not None and (_db is not self.store.db or not _db.in_transaction):raise ValueError('Rezerv etkin depo transaction gerektirir.')
        with (transaction(self.store) if _db is None else nullcontext(_db)) as db:
            old = db.execute('SELECT * FROM risk_reservations WHERE reservation_id=?', (reservation_id,)).fetchone()
            if old:
                if old['account_ref'] != self.account_ref or old['digest'] != digest(body):
                    raise ValueError('Rezervasyon kimliği başka kapsamla kullanılamaz.')
                if old['state'] == 'RELEASED':
                    raise ValueError('Serbest bırakılmış rezervasyon yeniden etkinleştirilemez.')
                return {'reservation_id': reservation_id, 'state': old['state'], 'duplicate': True}
            combined, capacity = self._combined(db,snapshot,exposures,reserving=True)
            if 'symbol_info' in snapshot and any(
                e.margin_mode == 'ISOLATED' and e.maintenance_brackets is None for e in combined
            ):
                from agentrader.bot.preflight_errors import PreflightRejection
                raise PreflightRejection('LIQUIDATION_UNAVAILABLE', 'Etkin izole rezervin bakım basamakları kanıtlanmadı.')
            if snapshot.get('portfolio_brackets') is not None:
                combined = self._current_tiers(combined, snapshot)
            risk = evaluate_portfolio(combined, capacity, snapshot['daily_loss'],
                                      snapshot['observed_at'], self.clock(), limits,
                                      collateral_valuation_verified=True)
            db.execute('INSERT INTO risk_reservations VALUES (?,?,?,?,?)',
                       (reservation_id, self.account_ref, canonical(body), digest(body), 'RESERVED'))
        return {'reservation_id': reservation_id, 'state': 'RESERVED', 'duplicate': False, 'risk': risk}

    @staticmethod
    def _current_tiers(combined, snapshot, exchange=None):
        from agentrader.bot.brackets import select_bracket, symbol_brackets
        observed_symbol=snapshot.get('symbol_info',{}).get('symbol')
        observed_ladder=snapshot.get('brackets')
        portfolio=snapshot.get('portfolio_brackets')
        if exchange is not None or observed_ladder or portfolio is not None:
            tiers={}
            ladders={observed_symbol:observed_ladder} if observed_ladder and any(e.symbol==observed_symbol for e in combined) else {}
            missing=sorted({e.symbol for e in combined}-ladders.keys())
            if missing and (portfolio is not None or exchange is not None):
                if portfolio is None:
                    portfolio=exchange.get('/fapi/v1/leverageBracket',{'symbol':missing[0]} if len(missing)==1 else None)
                ladders.update((s,symbol_brackets(portfolio,s)) for s in missing)
            for symbol,ladder in ladders.items():
                legs=[e for e in combined if e.symbol==symbol]
                total=sum((number(e.quantity)*number(e.notional_price or e.entry) for e in legs),number(0))
                tiers[symbol] = select_bracket(ladder,total,max(e.leverage for e in legs)), ladder
            combined = [
                replace(e, maintenance_ratio=str(tiers[e.symbol][0]['maintMarginRatio']),
                        maintenance_deduction=str(tiers[e.symbol][0].get('cum', 0)) if e.margin_mode == 'ISOLATED' else '0',
                        maintenance_brackets=tiers[e.symbol][1] if e.margin_mode == 'ISOLATED' else None)
                if e.symbol in tiers else e
                for e in combined
            ]
        return combined

    def evaluate(self,snapshot,limits,*,exchange=None,extra_exposures=(),standalone_symbol=None):
        """Keep all exposures and fees until terminal proof."""
        combined, capacity = self._combined(self.store.db,snapshot,extra_exposures)
        if not combined:raise ValueError('Hesap risk rezervi gerekli.')
        combined = self._current_tiers(combined, snapshot, exchange)
        if standalone_symbol is not None:
            own=[e for e in combined if e.symbol==standalone_symbol]
            if len(own)!=1:raise ValueError('Grid yenilemesi için tek bağlı sembol rezervi gerekli.')
            if len(combined)>1 or capacity!=number(snapshot['collateral']):
                evaluate_portfolio(own,snapshot['collateral'],snapshot['daily_loss'],
                                   snapshot['observed_at'],self.clock(),limits,collateral_valuation_verified=True)
        return evaluate_portfolio(combined,capacity,snapshot['daily_loss'],
            snapshot['observed_at'],self.clock(),limits,collateral_valuation_verified=True)

    def _verified(self, reservation_id):
        row = self.store.db.execute('SELECT * FROM risk_reservations WHERE reservation_id=?', (reservation_id,)).fetchone()
        if row is None or row['account_ref'] != self.account_ref:
            raise ValueError('Hesaba ait rezervasyon bulunamadı.')
        if digest(json.loads(row['body'])) != row['digest']:
            raise ValueError('Rezervasyon bütünlüğü doğrulanamadı.')
        return row

    def state(self, reservation_id):
        return self._verified(reservation_id)['state']

    def assert_binding(self,reservation_id,owner,plan_digest,exposures):
        row = self._verified(reservation_id)
        if row['state']=='RELEASED':raise ValueError('Etkin oturumun risk rezervi serbest bırakılamaz.')
        body={'owner':owner,'plan_digest':plan_digest,'exposures':exposures}
        if row['digest']!=digest(body):raise ValueError('Oturumun ortak risk rezervi plan içeriğiyle uyuşmuyor.')
        return row['state']

    def list_reservations(self,owner):
        result=[]
        for row in self.store.db.execute('SELECT * FROM risk_reservations WHERE account_ref=? ORDER BY rowid',(self.account_ref,)):
            body=json.loads(row['body'])
            if digest(body)!=row['digest']:raise ValueError('Risk rezervi listesi bütünlüğü uyuşmuyor.')
            if body['owner']!=owner:continue
            result.append({'reservation_id':row['reservation_id'],'state':row['state'],
                           'plan_digest':body['plan_digest'],'exposures':body['exposures'],
                           'has_session':self.store.db.execute('SELECT 1 FROM managed_sessions WHERE session_id=?',(row['reservation_id'],)).fetchone() is not None})
        return result

    def mark_submitted(self, reservation_id):
        if self.state(reservation_id) == 'RELEASED':
            raise ValueError('Serbest rezervasyonla emir gönderilemez.')
        with self.store.db:
            self.store.db.execute("UPDATE risk_reservations SET state='COMMITTED' WHERE reservation_id=?", (reservation_id,))

    def release(self, reservation_id, *, flat_verified, orders_terminal):
        self.state(reservation_id)
        if flat_verified is not True or orders_terminal is not True:
            raise ValueError('Rezerv ancak sıfır pozisyon ve terminal emir kanıtıyla bırakılır.')
        with self.store.db:
            self.store.db.execute("UPDATE risk_reservations SET state='RELEASED' WHERE reservation_id=?", (reservation_id,))

    def close_session(self,session,*,flat_verified,orders_terminal,_db=None):
        if (flat_verified is not True or orders_terminal is not True or
                session.get('active') is not False or session.get('status')!='CLOSED'):
            raise ValueError('Oturum ve risk rezervi yalnız doğrulanmış terminal durumda birlikte kapanır.')
        self.state(session['id'])
        if _db is not None and (_db is not self.store.db or not _db.in_transaction):
            raise ValueError('Oturum kapanışı etkin depo transaction gerektirir.')
        with (transaction(self.store) if _db is None else nullcontext(_db)) as db:
            db.execute("UPDATE risk_reservations SET state='RELEASED' WHERE reservation_id=? AND account_ref=?",
                       (session['id'],self.account_ref))
            db.execute('INSERT OR REPLACE INTO managed_sessions VALUES (?,?,0)',(session['id'],canonical(session)))

    def release_unused(self,reservation_id,owner,ownership):
        """Retire a pre-claim crash, never an uncertain or submitted order.

        Caller holds the execution lock. The account is reconciled first;
        plan cancellation and budget release commit together under SQLite lock.
        """
        from agentrader.shared.restore_fence import require_reviewed
        require_reviewed(self.store)
        self.state(reservation_id)
        ownership.verify()
        with transaction(self.store) as db:
            row=db.execute('SELECT * FROM risk_reservations WHERE reservation_id=?',(reservation_id,)).fetchone()
            body=json.loads(row['body'])
            if row['state']!='RESERVED' or body['owner']!=owner:
                raise ValueError('Yalnız gönderilmemiş ve aynı sahibe ait rezerv geri alınabilir.')
            if db.execute('SELECT 1 FROM managed_sessions WHERE session_id=?',(reservation_id,)).fetchone():
                raise ValueError('Oturumu bulunan rezerv bu yolla serbest bırakılamaz.')
            plans=db.execute('SELECT * FROM plan_versions WHERE digest=? AND owner=?',(body['plan_digest'],owner)).fetchall()
            if len(plans)!=1:raise ValueError('Kullanılmamış rezervin plan sahipliği belirsiz.')
            plan=plans[0]
            if (plan['action_id'] is not None or plan['session_id'] is not None or
                    plan['state'] in ('EXECUTING','MANAGING','NEEDS_REVIEW') or
                    db.execute('SELECT 1 FROM plan_actions WHERE plan_id=? AND version=?',(plan['plan_id'],plan['version'])).fetchone()):
                raise ValueError('Giriş hakkı kullanılmış/belirsiz; rezerv geri alınamaz.')
            # Cancel the unused authorization too, so a later claim cannot
            # race a now-released reservation into an unreserved entry.
            if plan['state'] not in ('CLOSED','REJECTED','CANCELED','EXPIRED','SUPERSEDED'):
                db.execute("UPDATE plan_versions SET state='CANCELED' WHERE plan_id=? AND version=?",(plan['plan_id'],plan['version']))
            db.execute('DELETE FROM plan_slots WHERE plan_id=? AND version=?',(plan['plan_id'],plan['version']))
            db.execute("UPDATE risk_reservations SET state='RELEASED' WHERE reservation_id=?",(reservation_id,))
        return {'state':'UNUSED_RESERVATION_RELEASED','reservation_id':reservation_id,'executed':False}
