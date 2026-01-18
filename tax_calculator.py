"""
中国海外投资税务计算器

基于中国税务法规实现海外股票交易的税务计算：
- FIFO成本匹配算法
- 年度税务结算
- 资本利得税计算（20%）
- 正负收益抵消
"""

from typing import List, Dict, Any, Optional
from datetime import datetime, date
from dataclasses import dataclass, field
from collections import defaultdict
import pandas as pd
from xlsx_parser import TransactionRecord


@dataclass
class Position:
    """持仓信息"""
    code_name: str
    quantity: float
    cost_basis: float  # 总成本/收入
    purchase_date: date
    is_short: bool = False  # 是否为空头头寸

    @property
    def average_cost(self) -> float:
        """平均成本/收入"""
        if self.is_short:
            return self.cost_basis / abs(self.quantity) if self.quantity < 0 else 0
        else:
            return self.cost_basis / self.quantity if self.quantity > 0 else 0


@dataclass
class TradeMatch:
    """交易匹配结果"""
    sell_transaction: TransactionRecord
    realized_gain: float
    matched_quantity: float
    matched_cost: float = 0  # 匹配的成本/买入金额


@dataclass
class ClearingTradeRecord:
    """清仓交易记录"""
    transaction: TransactionRecord  # 清仓交易
    realized_gain: float  # 已实现收益
    tax_base: float  # 该笔交易税基（正收益部分）


@dataclass
class TaxCalculation:
    """税务计算结果"""
    year: int
    stock_code: str
    currency: str  # 货币类型
    total_buy_amount: float  # 当期卖出股数对应的总买入金额（FIFO匹配）
    total_sell_amount: float  # 当期总卖出金额
    total_fees: float  # 当期总费用
    realized_gains: float  # 已实现收益
    tax_base: float  # 税基（正收益扣除费用）
    tax_rate: float = 0.20  # 资本利得税率20%

    @property
    def total_sells(self) -> float:
        """为了兼容性，保留total_sells属性"""
        return self.total_sell_amount

    @property
    def total_costs(self) -> float:
        """为了兼容性，保留total_costs属性"""
        return self.total_buy_amount

    @property
    def tax_amount(self) -> float:
        """应纳税额"""
        return max(0, self.tax_base * self.tax_rate)

    @property
    def net_tax_owed(self) -> float:
        """净应纳税额"""
        return self.tax_amount


class FIFOTransactionMatcher:
    """FIFO成本匹配器"""

    def __init__(self):
        self.positions: Dict[str, List[Position]] = defaultdict(list)

    def process_transaction(self, transaction: TransactionRecord) -> Optional[TradeMatch]:
        """
        处理单笔交易，返回匹配结果（如果是平仓交易）

        Args:
            transaction: 交易记录

        Returns:
            如果是平仓且有匹配的头寸，返回TradeMatch，否则返回None
        """
        stock_code = transaction.code_name

        # 多头开仓：买入开仓
        if transaction.direction == '买入开仓':
            self._add_long_position(transaction)
            return None

        # 空头开仓：卖出开仓
        elif transaction.direction == '卖出开仓':
            self._add_short_position(transaction)
            return None

        # 多头平仓：卖出平仓
        elif transaction.direction == '卖出平仓':
            return self._match_long_sell(transaction)

        # 空头平仓：买入平仓
        elif transaction.direction == '买入平仓':
            return self._match_short_cover(transaction)

        return None

    def _add_long_position(self, transaction: TransactionRecord):
        """添加多头持仓"""
        stock_code = transaction.code_name
        quantity = abs(transaction.quantity)  # 多头数量应该是正数
        total_cost = abs(transaction.amount)  # 买入金额应该是正数

        position = Position(
            code_name=stock_code,
            quantity=quantity,
            cost_basis=total_cost,
            purchase_date=transaction.transaction_time.date(),
            is_short=False
        )

        self.positions[stock_code].append(position)

    def _add_short_position(self, transaction: TransactionRecord):
        """添加空头头寸"""
        stock_code = transaction.code_name
        quantity = -abs(transaction.quantity)  # 空头数量应该是负数
        total_income = abs(transaction.amount)  # 卖出收入应该是正数

        position = Position(
            code_name=stock_code,
            quantity=quantity,
            cost_basis=total_income,
            purchase_date=transaction.transaction_time.date(),
            is_short=True
        )

        self.positions[stock_code].append(position)

    def _match_long_sell(self, sell_transaction: TransactionRecord) -> TradeMatch:
        """匹配卖出交易的成本"""
        stock_code = sell_transaction.code_name
        sell_quantity = abs(sell_transaction.quantity)  # 卖出数量
        sell_amount = abs(sell_transaction.amount)  # 卖出金额

        # 检查是否有足够的持仓
        long_positions = [p for p in self.positions.get(stock_code, []) if p.quantity > 0]
        total_available = sum(p.quantity for p in long_positions)

        if total_available < sell_quantity:
            raise ValueError(f"股票{stock_code}卖出数量{sell_quantity}超过可用持仓{total_available}")

        remaining_sell_quantity = sell_quantity
        total_cost_basis = 0

        # FIFO: 先进先出，使用最早的持仓
        for position in long_positions:
            if remaining_sell_quantity <= 0:
                break

            # 计算本次匹配的数量
            match_quantity = min(remaining_sell_quantity, position.quantity)
            cost_for_match = (match_quantity / position.quantity) * position.cost_basis

            # 更新持仓
            position.quantity -= match_quantity
            position.cost_basis -= cost_for_match
            total_cost_basis += cost_for_match
            remaining_sell_quantity -= match_quantity

        # 移除用完的持仓
        self.positions[stock_code] = [p for p in self.positions[stock_code] if p.quantity > 0]

        # 计算已实现收益
        sell_price = sell_amount / sell_quantity if sell_quantity > 0 else 0
        matched_sell_amount = sell_price * sell_quantity
        realized_gain = matched_sell_amount - total_cost_basis

        return TradeMatch(
            sell_transaction=sell_transaction,
            realized_gain=realized_gain,
            matched_quantity=sell_quantity,
            matched_cost=total_cost_basis  # 返回匹配的买入成本
        )

    def _match_short_cover(self, buy_transaction: TransactionRecord) -> TradeMatch:
        """匹配空头平仓交易"""
        stock_code = buy_transaction.code_name
        buy_quantity = abs(buy_transaction.quantity)  # 买入数量
        buy_amount = abs(buy_transaction.amount)  # 买入金额

        # 检查是否有足够的空头头寸
        short_positions = [p for p in self.positions.get(stock_code, []) if p.quantity < 0]
        total_short_available = sum(abs(p.quantity) for p in short_positions)

        if total_short_available < buy_quantity:
            raise ValueError(f"股票{stock_code}买入平仓数量{buy_quantity}超过空头头寸{total_short_available}")

        remaining_buy_quantity = buy_quantity
        total_sell_income = 0

        # FIFO: 先进先出，使用最早的空头头寸
        for position in short_positions:
            if remaining_buy_quantity <= 0:
                break

            available_short = abs(position.quantity)
            match_quantity = min(remaining_buy_quantity, available_short)

            # 计算匹配的卖出收入（按比例分配）
            income_for_match = (match_quantity / abs(position.quantity)) * position.cost_basis

            # 更新空头头寸：减少空头数量，相应减少cost_basis
            position.quantity += match_quantity  # 空头数量减少（朝向0）
            position.cost_basis -= income_for_match  # 相应减少cost_basis
            total_sell_income += income_for_match
            remaining_buy_quantity -= match_quantity

        # 移除用完的空头头寸
        self.positions[stock_code] = [p for p in self.positions[stock_code] if p.quantity < 0]

        # 计算空头收益：卖出收入 - 买入成本
        buy_price = buy_amount / buy_quantity if buy_quantity > 0 else 0
        matched_buy_amount = buy_price * buy_quantity
        realized_gain = total_sell_income - matched_buy_amount

        return TradeMatch(
            sell_transaction=buy_transaction,
            realized_gain=realized_gain,
            matched_quantity=buy_quantity,
            matched_cost=matched_buy_amount  # 返回匹配的买入成本
        )


class TaxCalculator:
    """税务计算器"""

    def __init__(self):
        self.matcher = FIFOTransactionMatcher()
        self.annual_results: Dict[int, Dict[str, TaxCalculation]] = defaultdict(dict)
        self.clearing_trades: List[ClearingTradeRecord] = []

    def calculate_annual_tax(self, transactions: List[TransactionRecord], tax_year: int) -> Dict[str, TaxCalculation]:
        """
        计算指定年度的税务（基于完整历史数据）

        Args:
            transactions: 完整历史交易记录列表
            tax_year: 税务年度

        Returns:
            按股票代码分组的税务计算结果
        """
        # 按时间排序所有交易
        sorted_transactions = sorted(transactions, key=lambda x: x.transaction_time)

        # 重置匹配器，准备处理完整历史
        self.matcher = FIFOTransactionMatcher()

        # 处理所有历史交易
        stock_yearly_results: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
            'currency': '',  # 货币类型
            'total_buy_amount': 0,  # 当期卖出股数对应的买入金额
            'total_sell_amount': 0,  # 当期卖出金额
            'total_fees': 0,  # 当期总费用
            'realized_gains': 0,
            'has_transactions': False
        })

        for transaction in sorted_transactions:
            transaction_year = transaction.transaction_time.year

            # 记录指定年度的所有交易费用（不管是开仓还是平仓）
            if transaction_year == tax_year:
                stock_yearly_results[transaction.code_name]['has_transactions'] = True
                stock_yearly_results[transaction.code_name]['total_fees'] += transaction.total_fee
                if not stock_yearly_results[transaction.code_name]['currency']:
                    stock_yearly_results[transaction.code_name]['currency'] = transaction.currency

            # 处理开仓交易（建立持仓）
            if transaction.direction in ['买入开仓', '卖出开仓']:
                self.matcher.process_transaction(transaction)

            # 处理平仓交易（计算收益）
            elif transaction.direction in ['卖出平仓', '买入平仓']:
                # 进行FIFO匹配（基于完整历史持仓）
                match_result = self.matcher.process_transaction(transaction)

                # 只记录指定年度的收益和清仓交易详情
                if transaction_year == tax_year:
                    if match_result:
                        stock_yearly_results[transaction.code_name]['realized_gains'] += match_result.realized_gain
                        # 累积当期卖出股数对应的买入金额（精确匹配）
                        stock_yearly_results[transaction.code_name]['total_buy_amount'] += match_result.matched_cost
                        # 累积当期卖出金额
                        stock_yearly_results[transaction.code_name]['total_sell_amount'] += abs(transaction.amount)

                        # 记录清仓交易详情
                        clearing_record = ClearingTradeRecord(
                            transaction=transaction,
                            realized_gain=match_result.realized_gain,
                            tax_base=max(0, match_result.realized_gain)  # 该笔交易的税基
                        )
                        self.clearing_trades.append(clearing_record)

        # 生成税务计算结果
        tax_calculations = {}
        for stock_code, results in stock_yearly_results.items():
            # 如果该股票在指定年度没有任何交易，跳过
            if not results['has_transactions']:
                continue

            realized_gains = results['realized_gains']
            tax_base = max(0, realized_gains)  # 只对正收益征税

            total_fees = results['total_fees']
            tax_base = max(0, realized_gains - total_fees)  # 税基 = max(0, 已实现收益 - 总费用)

            tax_calculation = TaxCalculation(
                year=tax_year,
                stock_code=stock_code,
                currency=results['currency'],
                total_buy_amount=results['total_buy_amount'],
                total_sell_amount=results['total_sell_amount'],
                total_fees=total_fees,
                realized_gains=realized_gains,
                tax_base=tax_base
            )

            tax_calculations[stock_code] = tax_calculation

        self.annual_results[tax_year] = tax_calculations
        return tax_calculations

    def generate_tax_report(self, tax_year: int) -> pd.DataFrame:
        """生成税务报告"""
        if tax_year not in self.annual_results:
            return pd.DataFrame()

        calculations = list(self.annual_results[tax_year].values())

        if not calculations:
            return pd.DataFrame()

        data = []
        for calc in calculations:
            data.append({
                '年度': calc.year,
                '货币': calc.currency,
                '股票代码': calc.stock_code,
                '总卖出金额': calc.total_sell_amount,
                '总买入金额': calc.total_buy_amount,
                '总费用': calc.total_fees,
                '已实现收益': calc.realized_gains,
                '税基': calc.tax_base,
                '税率': f"{calc.tax_rate * 100}%",
                '应纳税额': calc.net_tax_owed
            })

        df = pd.DataFrame(data)

        # 打印货币汇总信息
        self._print_currency_summary(df, tax_year, calculations[0].tax_rate)

        return df

    def _print_currency_summary(self, df: pd.DataFrame, tax_year: int, tax_rate: float) -> None:
        """打印按货币分组的汇总信息"""
        print(f"\n=== {tax_year}年度税务汇总 ===")

        # 按货币分组统计
        currency_groups = df.groupby('货币')

        for currency, group in currency_groups:
            if currency:  # 跳过空货币行
                sell_total = group['总卖出金额'].sum()
                buy_total = group['总买入金额'].sum()
                fee_total = group['总费用'].sum()
                gain_total = group['已实现收益'].sum()
                tax_base = max(0, gain_total - fee_total)  # 扣除费用后的税基
                tax_amount = tax_base * tax_rate

                print(f"\n{currency}货币:")
                print(f"  总卖出金额: {sell_total:.0f}")
                print(f"  总买入金额: {buy_total:.0f}")
                print(f"  总费用: {fee_total:.0f}")
                print(f"  已实现收益: {gain_total:.0f}")
                print(f"  税基: {tax_base:.0f}")
                print(f"  应纳税额: {tax_amount:.0f}")

        # 总计
        total_sell = df['总卖出金额'].sum()
        total_buy = df['总买入金额'].sum()
        total_fee = df['总费用'].sum()
        total_gain = df['已实现收益'].sum()
        total_tax_base = max(0, total_gain - total_fee)
        total_tax_amount = total_tax_base * tax_rate

        print(f"\n总计:")
        print(f"  总卖出金额: {total_sell:.0f}")
        print(f"  总买入金额: {total_buy:.0f}")
        print(f"  总费用: {total_fee:.0f}")
        print(f"  已实现收益: {total_gain:.0f}")
        print(f"  税基: {total_tax_base:.0f}")
        print(f"  应纳税额: {total_tax_amount:.0f}")
        print(f"  税率: {tax_rate * 100}%")
        print(f"  年度: {tax_year}")


    def save_clearing_trades(self, output_file: str = 'clearing_trades.csv') -> None:
        """
        保存清仓交易记录到CSV文件

        Args:
            output_file: 输出文件名
        """
        if not self.clearing_trades:
            print("没有清仓交易记录可保存")
            return

        # 转换为DataFrame
        data = []
        for record in self.clearing_trades:
            transaction = record.transaction
            data.append({
                '成交时间': transaction.transaction_time,
                '账户名称': transaction.account_name,
                '账户号码': transaction.account_number,
                '品类': transaction.category,
                '代码名称': transaction.code_name,
                '交易所/市场': transaction.market,
                '方向': transaction.direction,
                '交收日期': transaction.settlement_date,
                '币种': transaction.currency,
                '数量/面值': transaction.quantity,
                '价格': transaction.price,
                '成交金额': transaction.amount,
                '总费用': transaction.total_fee,
                '变动金额': transaction.change_amount,
                '已实现收益': record.realized_gain,
                '税基': record.tax_base
            })

        df = pd.DataFrame(data)

        # 保存到CSV
        df.to_csv(output_file, index=False, encoding='utf-8-sig')
        print(f"💾 清仓交易记录已保存到 {output_file}（共 {len(df)} 条记录）")


def calculate_tax_for_year(transactions: List[TransactionRecord], tax_year: int, save_clearing_trades: bool = True) -> pd.DataFrame:
    """
    便捷函数：计算指定年度的税务并返回报告

    Args:
        transactions: 交易记录列表
        tax_year: 税务年度
        save_clearing_trades: 是否保存清仓交易记录到文件

    Returns:
        税务报告DataFrame
    """
    calculator = TaxCalculator()
    calculator.calculate_annual_tax(transactions, tax_year)

    # 保存清仓交易记录
    if save_clearing_trades:
        output_file = f'clearing_trades_{tax_year}.csv'
        calculator.save_clearing_trades(output_file)

    return calculator.generate_tax_report(tax_year)