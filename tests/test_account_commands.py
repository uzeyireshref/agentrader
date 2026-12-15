import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentrader.bot.account_commands import AccountCommands
from agentrader.shared.config import Config
from agentrader.shared.exchange import ExchangeError
from agentrader.shared.state import StateStore


class SettingsExchange:
    def __init__(self):
        self.config=Config('key','secret');self.calls=[];self.leverage=10
        self.margin='CROSSED';self.dual=False;self.multi=False;self.burn=False
        self.positions=[];self.orders=[];self.algos=[];self.lose_response=False;self.reject=False
        self.coin_positions=[];self.coin_orders=[];self.coin_algos=[];self.coin_read_error=False
    def sync_time(self):pass
    def get(self,path,params=None):
        if path.startswith('/dapi/'):
            if self.coin_read_error:raise ExchangeError('CM unavailable',delivery_status='NOT_SENT')
            if path.endswith('positionRisk'):return self.coin_positions
            if path.endswith('openOrders'):return self.coin_orders
            if path.endswith('openAlgoOrders'):return self.coin_algos
            if path.endswith('dual'):return {'dualSidePosition':self.dual}
        if path.endswith('positionRisk'):return self.positions
        if path.endswith('openOrders'):return self.orders
        if path.endswith('openAlgoOrders'):return self.algos
        if path.endswith('symbolConfig'):return [{'symbol':'BTCUSDT','leverage':self.leverage,'marginType':self.margin}]
        if path.endswith('leverageBracket'):return [{'symbol':'BTCUSDT','brackets':[{'initialLeverage':20,'notionalFloor':0,'notionalCap':100000,'maintMarginRatio':'.004','cum':0}]}]
        if path.endswith('dual'):return {'dualSidePosition':self.dual}
        if path.endswith('/accountConfig'):return {'canTrade':True,'multiAssetsMargin':self.multi,'dualSidePosition':self.dual}
        if path.endswith('multiAssetsMargin'):return {'multiAssetsMargin':self.multi}
        if path.endswith('feeBurn'):return {'feeBurn':self.burn}
        raise AssertionError(path)
    def request(self,method,path,params):
        self.calls.append((method,path,params))
        if self.reject:raise ExchangeError('rejected',-2019,400,delivery_status='REJECTED')
        if path.endswith('leverage'):self.leverage=params['leverage']
        elif path.endswith('marginType'):self.margin=params['marginType']
        elif path.endswith('dual'):self.dual=params['dualSidePosition']=='true'
        elif path.endswith('multiAssetsMargin'):self.multi=params['multiAssetsMargin']=='true'
        elif path.endswith('feeBurn'):self.burn=params['feeBurn']=='true'
        else:raise AssertionError(path)
        if self.lose_response:raise ExchangeError('lost',delivery_status='UNKNOWN')
        return {}


class AccountCommandTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(dir=Path.cwd());self.path=Path(self.folder.name)/'state.sqlite3'
        self.store=StateStore(self.path);self.x=SettingsExchange();self.service=AccountCommands(self.x,self.store,'owner')
    def tearDown(self):self.store.close();self.folder.cleanup()
    def command(self,kind='LEVERAGE',value=20,symbol='BTCUSDT'):
        return self.service.prepare(kind,value,symbol)
    def apply(self,p,**kwargs):return self.service.apply(p['command_id'],p['digest'],**kwargs)

    def test_prepare_is_not_a_mutation_or_approval(self):
        p=self.command();self.assertEqual(p['state'],'PREPARED');self.assertEqual(self.x.calls,[])
        with self.assertRaises(ValueError):self.service.apply(p['command_id'],'wrong')
        self.assertEqual(self.x.calls,[])

    def test_exact_leverage_change_is_queried_and_not_repeated(self):
        p=self.command();self.assertEqual(self.apply(p)['state'],'APPLIED')
        self.assertEqual(self.apply(p)['state'], 'APPLIED')
        self.assertEqual(self.x.leverage, 20)
        self.assertEqual(self.x.calls, [('POST', '/fapi/v1/leverage', {'symbol': 'BTCUSDT', 'leverage': 20})])

        # A successful transport response with an unchanged setting is not confirmation.
        pending = self.command(value=15)
        with patch.object(self.x, 'request', return_value={}) as post:
            self.assertEqual(self.apply(pending)['state'], 'UNKNOWN')
            self.assertTrue(self.store.unresolved_account_command())
            self.x.leverage = 15
            self.assertEqual(self.apply(pending)['state'], 'APPLIED')
            post.assert_called_once()
        self.assertFalse(self.store.unresolved_account_command())

    def test_noop_current_setting_never_posts(self):
        p=self.command(value=10);self.assertEqual(self.apply(p)['state'],'APPLIED')
        self.assertEqual(self.x.calls,[])

    def test_lost_response_is_resolved_by_state_read_without_repost(self):
        self.x.lose_response=True;p=self.command()
        self.assertEqual(self.apply(p)['state'],'APPLIED')
        self.store.close();self.store=StateStore(self.path)
        restarted=AccountCommands(self.x,self.store,'owner')
        self.assertEqual(restarted.apply(p['command_id'],p['digest'])['state'], 'APPLIED')
        self.assertEqual(self.x.leverage, 20)
        self.assertFalse(self.store.unresolved_account_command())
        self.assertEqual(len(self.x.calls),1)

    def test_pending_unknown_command_blocks_new_configuration(self):
        p=self.command();self.service.set_state(p['command_id'],'UNKNOWN')
        other=self.command(value=15)
        with self.assertRaises(ValueError):self.apply(other)
        self.assertTrue(self.store.unresolved_account_command())
        self.assertEqual(self.x.calls,[])

    def test_open_position_blocks_configuration_even_if_net_hedged(self):
        self.x.positions=[{'symbol':'BTCUSDT','positionAmt':'1'},{'symbol':'BTCUSDT','positionAmt':'-1'}]
        p=self.command()
        with self.assertRaises(ValueError):self.apply(p)
        self.assertEqual(self.x.calls,[])

    def test_symbol_settings_ignore_other_symbols_after_exact_confirmation(self):
        self.x.positions = [{'symbol': 'ETHUSDT', 'positionAmt': '1'}]
        self.x.orders = [{'symbol': 'ETHUSDT'}]
        self.x.algos = [{'symbol': 'ETHUSDT'}]
        for kind, value in (('LEVERAGE', 20), ('MARGIN_TYPE', 'ISOLATED')):
            with self.subTest(kind=kind):
                prepared = self.command(kind, value)
                calls_before = list(self.x.calls)
                with self.assertRaisesRegex(ValueError, 'onayı'):
                    self.service.apply(prepared['command_id'], 'wrong')
                self.assertEqual(self.x.calls, calls_before)
                self.assertEqual(self.apply(prepared)['state'], 'APPLIED')
                proof = self.store.db.execute('SELECT body FROM account_command_checks WHERE command_id=?',
                                              (prepared['command_id'],)).fetchone()[0]
                self.assertIn('"symbol":"BTCUSDT"', proof)
        self.assertEqual(len(self.x.calls), 2)

    def test_symbol_settings_block_target_orders_and_missing_scope(self):
        for collection, row in (('orders', {'symbol': 'BTCUSDT'}), ('algos', {'symbol': 'BTCUSDT'}),
                                ('orders', {'orderId': 1})):
            with self.subTest(collection=collection, row=row):
                setattr(self.x, collection, [row])
                with self.assertRaises(ValueError):
                    self.apply(self.command())
                setattr(self.x, collection, [])
        self.assertEqual(self.x.calls, [])

    def test_global_mode_change_requires_cross_product_checks(self):
        self.x.orders = [{'symbol': 'ETHUSDT'}]
        with self.assertRaisesRegex(ValueError, 'emirsiz'):
            self.apply(self.command('POSITION_MODE', True, None))
        self.x.orders = []
        p=self.command('POSITION_MODE',True,None)
        self.x.coin_read_error=True
        with self.assertRaises(ExchangeError):self.apply(p,cross_product_flat_verified=True)
        self.x.coin_read_error=False
        for field, row in [('coin_orders', {}), ('coin_algos', {}), ('coin_positions', {'positionAmt': '-1'})]:
            with self.subTest(field=field), patch.object(self.x, field, [row]), self.assertRaises(ValueError):
                self.apply(p, cross_product_flat_verified=True)
            self.assertFalse(self.x.calls)
        self.assertEqual(self.apply(p)['state'],'APPLIED')
        self.assertTrue(self.x.dual)
        self.assertEqual(len(self.x.calls), 1)

    def test_symbol_margin_and_fee_preferences(self):
        for kind,value,symbol in [('MARGIN_TYPE','ISOLATED','BTCUSDT'),('FEE_BURN',True,None)]:
            p=self.command(kind,value,symbol)
            self.assertEqual(self.apply(p)['state'],'APPLIED')

        self.assertEqual((self.x.margin, self.x.burn), ('ISOLATED', True))
        self.assertEqual(len(self.x.calls), 2)

    def test_expired_command_does_not_mutate(self):
        p=self.command()
        with patch('agentrader.bot.account_commands.time.time',return_value=p['expires_at']+1):
            self.assertEqual(self.apply(p)['state'],'EXPIRED')
        self.assertEqual(self.x.calls,[])

    def test_different_key_cannot_reuse_command(self):
        p=self.command();self.x.config=Config('different-key','different-secret')
        other=AccountCommands(self.x,self.store,'owner')
        with self.assertRaises(ValueError):other.apply(p['command_id'],p['digest'])
        self.assertFalse(self.x.calls)

    def test_definitive_rejection_is_not_unknown_or_retried(self):
        self.x.reject=True;p=self.command()
        self.assertEqual(self.apply(p)['state'],'REJECTED')
        self.assertEqual(self.apply(p)['state'], 'REJECTED')
        self.assertEqual(len(self.x.calls), 1)
        self.assertEqual(self.x.leverage, 10)
        self.assertFalse(self.store.unresolved_account_command())

    def test_unsupported_leverage_never_posts(self):
        p=self.command(value=100)
        with self.assertRaises(ValueError):self.apply(p)
        self.assertEqual(self.x.calls,[])
