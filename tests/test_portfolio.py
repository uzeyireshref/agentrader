import unittest
from dataclasses import replace
from decimal import Decimal

from agentrader.bot.portfolio import Exposure,evaluate_portfolio,liquidation_price
from agentrader.bot.risk import RiskLimits
from agentrader.bot.preflight_errors import PreflightRejection


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.limits=replace(RiskLimits(),max_notional=Decimal('1000'),max_trade_loss=Decimal('50'),
                            max_total_loss=Decimal('100'),max_positions=4,max_daily_loss=Decimal('100'))
        self.leg=Exposure('BTCUSDT','LONG','.002','75000','74000',20,'CROSSED','.004')

    def evaluate(self,legs=None,collateral='5000',**changes):
        return evaluate_portfolio(legs or [self.leg],collateral,'0',100,101,self.limits,
                                  collateral_valuation_verified=True,**changes)

    def test_available_balance_is_not_gross_wallet_capacity(self):
        # 100 gross, 40 already committed, 60 available. The portfolio model
        # deliberately requires all envelopes to fit, even with no profile caps.
        old = replace(self.leg, quantity='8', entry='100', stop='99')
        new = replace(old, symbol='ETHUSDT', quantity='5')
        def check(legs, available):
            return evaluate_portfolio(legs,available,None,100,101,RiskLimits(),
                                      collateral_valuation_verified=True)
        self.assertEqual(Decimal(check([new],'60')['initial_margin']), 25)
        self.assertEqual(Decimal(check([old,new],'100')['initial_margin']), 65)
        with self.assertRaisesRegex(ValueError, 'teminatı'):
            check([old,new],'60')

    def test_nominal_margin_and_stop_are_different(self):
        r=self.evaluate()
        self.assertEqual(Decimal(r['notional']),150)
        self.assertEqual(Decimal(r['initial_margin']),Decimal('7.5'))
        self.assertEqual(Decimal(r['stop_loss_excluding_costs']),2)

    def test_long_and_short_hedge_risk_is_not_netted(self):
        short=replace(self.leg,direction='SHORT',stop='76000')
        r=self.evaluate([self.leg,short])
        self.assertEqual(Decimal(r['notional']),300)
        self.assertEqual(Decimal(r['stop_loss_excluding_costs']),4)
        self.assertEqual(len(r['positions']),2)
        self.assertCountEqual([(p['direction'], Decimal(p['notional'])) for p in r['positions']],
                              [('LONG', 150), ('SHORT', 150)])
        self.assertEqual(Decimal(r['initial_margin']), 15)

    def test_pending_entries_aggregate_instead_of_releasing_risk(self):
        r=self.evaluate([self.leg,self.leg])
        self.assertEqual(Decimal(r['initial_margin']),15)
        self.assertEqual(len(r['positions']),1)
        self.assertEqual(Decimal(r['notional']), 300)
        self.assertEqual(Decimal(r['stop_loss_excluding_costs']), 4)

    def test_isolated_stop_beyond_liquidation_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'likidasyon'):
            self.evaluate([replace(self.leg,margin_mode='ISOLATED',stop='70000')])

    def test_verified_extra_isolated_margin_can_move_liquidation(self):
        r=self.evaluate([replace(self.leg,margin_mode='ISOLATED',stop='70000',extra_isolated_margin='20')])
        self.assertEqual(Decimal(r['initial_margin']),Decimal('27.5'))
        self.assertAlmostEqual(Decimal(r['positions'][0]['estimated_liquidation']),
                               Decimal('122.5') / Decimal('.001992'), places=10)

    def test_insufficient_margin_and_stale_snapshot_block(self):
        with self.assertRaises(ValueError):self.evaluate(collateral='1')
        with self.assertRaises(ValueError):
            evaluate_portfolio([self.leg],'5000','0',100,200,self.limits,collateral_valuation_verified=True)

    def test_unvalued_collateral_never_assumed_usdt(self):
        with self.assertRaises(ValueError):evaluate_portfolio([self.leg],'5000','0',100,101,self.limits)

    def test_loss_budget_is_not_multiplied_by_leverage(self):
        large = replace(self.leg, quantity='.02', stop='70000')
        with self.assertRaises(PreflightRejection) as nominal:
            self.evaluate([large])
        self.assertEqual(nominal.exception.reason, 'NOTIONAL_LIMIT')

        # Keep notional below 1000. Only the 50 loss cap should reject this leg.
        leg = replace(large, quantity='.01')
        self.assertLess(Decimal(self.evaluate([replace(leg, stop='71000')])['risk_with_fee_reserve']), 50)
        with self.assertRaises(PreflightRejection) as loss:
            self.evaluate([leg])
        self.assertEqual(loss.exception.reason, 'TRADE_RISK_LIMIT')

    def test_inconsistent_profiles_same_position_are_rejected(self):
        with self.assertRaises(ValueError):self.evaluate([self.leg,replace(self.leg,leverage=10)])

    def test_formula_direction_and_nan_validation(self):
        self.assertEqual(liquidation_price('LONG','1','100','10','.01'), Decimal(90) / Decimal('.99'))
        self.assertEqual(liquidation_price('SHORT','1','100','10','.01'), Decimal(110) / Decimal('1.01'))
        with self.assertRaises(ValueError):liquidation_price('LONG','NaN','100','10','.01')

    def test_short_loss_and_nominal_use_separate_conservative_prices(self):
        leg=replace(self.leg,direction='SHORT',entry='73000',stop='79000',notional_price='79000')
        r=self.evaluate([leg])
        self.assertEqual(Decimal(r['notional']),158)
        self.assertEqual(Decimal(r['stop_loss_excluding_costs']),12)
        self.assertEqual(Decimal(r['fee_reserve']),Decimal('.316'))

    def test_isolated_reserve_does_not_invent_extra_liquidation_margin(self):
        leg=replace(self.leg,margin_mode='ISOLATED',stop='70000',notional_price='150000')
        with self.assertRaisesRegex(ValueError,'likidasyon'):self.evaluate([leg])
