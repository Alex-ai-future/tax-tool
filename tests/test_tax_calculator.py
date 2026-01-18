import pytest
from datetime import datetime
from xlsx_parser import TransactionRecord
from tax_calculator import FIFOTransactionMatcher, TaxCalculator, TaxCalculation

def create_tx(
    time_str: str, 
    direction: str, 
    code: str, 
    quantity: float, 
    price: float, 
    amount: float = None
) -> TransactionRecord:
    """辅助函数：创建交易记录"""
    if amount is None:
        amount = quantity * price
    
    return TransactionRecord(
        transaction_time=datetime.fromisoformat(time_str),
        account_name="Test Account",
        account_number="123456",
        category="证券",
        code_name=code,
        market="US",
        direction=direction,
        settlement_date=time_str[:10],
        currency="USD",
        quantity=quantity,
        price=price,
        amount=amount,
        total_fee=0,
        change_amount=-amount if "买入" in direction else amount
    )

class TestFIFOTransactionMatcher:
    """测试 FIFO 匹配逻辑"""

    @pytest.mark.parametrize("buys, sell, expected_gain", [
        # 场景 1: 简单买卖
        (
            [("2022-01-01T10:00:00", "买入开仓", "AAPL", 100, 150)],
            ("2022-02-01T10:00:00", "卖出平仓", "AAPL", 100, 160),
            1000.0  # (160-150) * 100
        ),
        # 场景 2: FIFO 验证（分批买入）
        (
            [
                ("2022-01-01T10:00:00", "买入开仓", "AAPL", 100, 100),
                ("2022-01-02T10:00:00", "买入开仓", "AAPL", 100, 200),
            ],
            ("2022-02-01T10:00:00", "卖出平仓", "AAPL", 150, 250),
            # 100 股从第一笔买入 (250-100)*100 = 15000
            # 50 股从第二笔买入 (250-200)*50 = 2500
            # 总计 17500
            17500.0
        ),
        # 场景 3: 卖出大于持仓（应抛出异常）
        (
            [("2022-01-01T10:00:00", "买入开仓", "AAPL", 50, 100)],
            ("2022-02-01T10:00:00", "卖出平仓", "AAPL", 100, 150),
            None  # 应抛出异常
        )
    ])
    def test_fifo_matching(self, buys, sell, expected_gain):
        matcher = FIFOTransactionMatcher()
        for b in buys:
            matcher.process_transaction(create_tx(*b))

        if expected_gain is None:
            # 应抛出异常的情况
            with pytest.raises(ValueError, match="超过可用持仓"):
                matcher.process_transaction(create_tx(*sell))
        else:
            # 正常情况
            result = matcher.process_transaction(create_tx(*sell))
            assert result is not None
            assert pytest.approx(result.realized_gain) == expected_gain

    def test_short_position_matching(self):
        """测试做空交易的 FIFO 匹配"""
        matcher = FIFOTransactionMatcher()

        # 卖出开仓：以 150 价格卖出 100 股
        matcher.process_transaction(create_tx("2022-01-01T10:00:00", "卖出开仓", "AAPL", -100, 150))

        # 买入平仓：以 100 价格买入 100 股
        result = matcher.process_transaction(create_tx("2022-02-01T10:00:00", "买入平仓", "AAPL", 100, 100))

        assert result is not None
        # 空头收益：卖出收入(150*100) - 买入成本(100*100) = 15000 - 10000 = 5000
        assert pytest.approx(result.realized_gain) == 5000.0

    def test_multiple_short_positions(self):
        """测试多个空头头寸的 FIFO 匹配"""
        matcher = FIFOTransactionMatcher()

        # 第一次卖出开仓：卖出 100 股 @ 100
        matcher.process_transaction(create_tx("2022-01-01T10:00:00", "卖出开仓", "AAPL", -100, 100))

        # 第二次卖出开仓：卖出 100 股 @ 200
        matcher.process_transaction(create_tx("2022-01-02T10:00:00", "卖出开仓", "AAPL", -100, 200))

        # 买入平仓 150 股 @ 150
        result = matcher.process_transaction(create_tx("2022-02-01T10:00:00", "买入平仓", "AAPL", 150, 150))

        assert result is not None
        # 匹配计算：
        # 100 股从第一次卖出：收入 100*100 = 10000，成本 100*150 = 15000，收益 10000-15000 = -5000
        # 50 股从第二次卖出：收入 50*200 = 10000，成本 50*150 = 7500，收益 10000-7500 = 2500
        # 总收益：-5000 + 2500 = -2500
        assert pytest.approx(result.realized_gain) == -2500.0

    def test_partial_short_cover(self):
        """测试部分平仓空头头寸"""
        matcher = FIFOTransactionMatcher()

        # 卖出开仓 100 股 @ 150
        matcher.process_transaction(create_tx("2022-01-01T10:00:00", "卖出开仓", "AAPL", -100, 150))

        # 买入平仓 50 股 @ 100
        result = matcher.process_transaction(create_tx("2022-02-01T10:00:00", "买入平仓", "AAPL", 50, 100))

        assert result is not None
        # 部分平仓：卖出收入(150*50) - 买入成本(100*50) = 7500 - 5000 = 2500
        assert pytest.approx(result.realized_gain) == 2500.0

class TestTaxCalculator:
    """测试税务计算逻辑"""

    def test_annual_offset(self):
        """测试年度内不同股票损益相抵"""
        txs = [
            # AAPL 盈利 1000
            create_tx("2022-01-01T10:00:00", "买入开仓", "AAPL", 100, 100),
            create_tx("2022-02-01T10:00:00", "卖出平仓", "AAPL", 100, 110),
            # TSLA 亏损 500
            create_tx("2022-01-01T10:00:00", "买入开仓", "TSLA", 10, 1000),
            create_tx("2022-02-01T10:00:00", "卖出平仓", "TSLA", 10, 950),
        ]
        
        calc = TaxCalculator()
        report = calc.calculate_annual_tax(txs, 2022)
        
        # 验证单个股票结果
        assert "AAPL" in report
        assert report["AAPL"].realized_gains == 1000.0
        assert "TSLA" in report
        assert report["TSLA"].realized_gains == -500.0
        
        # 验证年度汇总报告（汇总信息现在打印到控制台，不在DataFrame中）
        df = calc.generate_tax_report(2022)
        # 验证DataFrame中不包含汇总行
        summary_row = df[df['股票代码'] == '年度净收益']
        assert len(summary_row) == 0
        # 验证总收益计算正确（AAPL盈利1000 + TSLA亏损500 = 净盈利500）
        assert df['已实现收益'].sum() == 500.0

    def test_negative_annual_gain(self):
        """测试年度净收益为负的情况"""
        txs = [
            create_tx("2022-01-01T10:00:00", "买入开仓", "AAPL", 100, 100),
            create_tx("2022-02-01T10:00:00", "卖出平仓", "AAPL", 100, 50), # 亏损 5000
        ]

        calc = TaxCalculator()
        calc.calculate_annual_tax(txs, 2022)
        df = calc.generate_tax_report(2022)

        # 汇总信息现在打印到控制台，不在DataFrame中
        summary_row = df[df['股票代码'] == '年度净收益']
        assert len(summary_row) == 0
        # 验证亏损计算正确
        assert df['已实现收益'].sum() == -5000.0

    def test_cross_year_cost_basis(self):
        """测试跨年度成本追踪"""
        txs = [
            # 2022 年买入
            create_tx("2022-12-01T10:00:00", "买入开仓", "AAPL", 100, 100),
            # 2023 年卖出
            create_tx("2023-01-01T10:00:00", "卖出平仓", "AAPL", 100, 150),
        ]
        
        calc = TaxCalculator()
        
        # 计算 2022 年（应无已实现收益）
        report_2022 = calc.calculate_annual_tax(txs, 2022)
        # AAPL 在 2022 年只有买入，total_costs 应为 10000，但 realized_gains 为 0
        assert report_2022["AAPL"].realized_gains == 0
        
        # 计算 2023 年
        report_2023 = calc.calculate_annual_tax(txs, 2023)
        assert report_2023["AAPL"].realized_gains == 5000.0
        assert report_2023["AAPL"].tax_base == 5000.0

    def test_short_tax_calculation(self):
        """测试包含空头交易的年度税务计算"""
        txs = [
            # 多头交易：AAPL 盈利 1000
            create_tx("2022-01-01T10:00:00", "买入开仓", "AAPL", 100, 100),
            create_tx("2022-02-01T10:00:00", "卖出平仓", "AAPL", 100, 110),
            # 空头交易：TSLA 盈利 2000
            create_tx("2022-01-01T10:00:00", "卖出开仓", "TSLA", -10, 200),  # 卖出 10 股 @ 200
            create_tx("2022-02-01T10:00:00", "买入平仓", "TSLA", 10, 180),   # 买入 10 股 @ 180
        ]

        calc = TaxCalculator()
        report = calc.calculate_annual_tax(txs, 2022)

        # 验证多头交易结果
        assert "AAPL" in report
        assert report["AAPL"].realized_gains == 1000.0

        # 验证空头交易结果
        assert "TSLA" in report
        # 空头收益：卖出收入(200*10) - 买入成本(180*10) = 2000 - 1800 = 200
        assert report["TSLA"].realized_gains == 200.0

        # 验证年度汇总（汇总信息现在打印到控制台，不在DataFrame中）
        df = calc.generate_tax_report(2022)
        summary_row = df[df['股票代码'] == '年度净收益']
        assert len(summary_row) == 0
        # 验证总收益计算正确（AAPL盈利1000 + TSLA盈利200 = 净盈利1200）
        assert df['已实现收益'].sum() == 1200.0