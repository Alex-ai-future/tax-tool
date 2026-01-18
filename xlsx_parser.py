import pandas as pd
import os
import glob
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field, field_validator, ConfigDict
from datetime import datetime


class TransactionRecord(BaseModel):
    """交易记录数据模型"""
    transaction_time: datetime = Field(..., description="成交时间")
    account_name: str = Field(..., description="账户名称")
    account_number: str = Field(..., description="账户号码")
    category: str = Field(..., description="品类")
    code_name: str = Field(..., description="代码名称")
    market: str = Field(..., description="交易所/市场")
    direction: str = Field(..., description="方向")
    settlement_date: str = Field(..., description="交收日期")
    currency: str = Field(..., description="币种")
    quantity: float = Field(..., description="数量/面值")
    price: float = Field(..., gt=0, description="价格")
    amount: float = Field(..., description="成交金额")
    total_fee: float = Field(..., ge=0, description="总费用")
    change_amount: float = Field(..., description="变动金额")

    @field_validator('account_number', 'code_name', mode='before')
    @classmethod
    def convert_to_string(cls, v):
        return str(v) if v is not None else v

    @field_validator('transaction_time', mode='before')
    @classmethod
    def parse_datetime(cls, v):
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace('Z', '+00:00'))
        return v

    model_config = ConfigDict()

    def dict(self):
        """向后兼容的dict方法"""
        return self.model_dump()

    def json(self):
        """向后兼容的json方法"""
        return self.model_dump_json()


def parse_xlsx_futu(file_path: str, sheet_name: str = '证券-交易流水') -> List[TransactionRecord]:
    """
    解析 xlsx 文件中的交易流水 sheet，返回结构化的交易记录列表。

    使用 Pydantic 进行数据验证和类型安全。

    Args:
        file_path: xlsx 文件路径
        sheet_name: sheet 名称，默认为 '证券-交易流水'

    Returns:
        List[TransactionRecord]: 验证后的交易记录列表
    """
    # 读取 Excel 文件
    df = pd.read_excel(file_path, sheet_name=sheet_name)

    # 列名映射到英文
    column_mapping = {
        '成交时间': 'transaction_time',
        '账户名称': 'account_name',
        '账户号码': 'account_number',
        '品类': 'category',
        '代码名称': 'code_name',
        '交易所/市场': 'market',
        '方向': 'direction',
        '交收日期': 'settlement_date',
        '币种': 'currency',
        '数量/面值': 'quantity',
        '价格': 'price',
        '成交金额': 'amount',
        '总费用': 'total_fee',
        '变动金额': 'change_amount'
    }

    # 重命名列
    df.rename(columns=column_mapping, inplace=True)

    # 合并相同时间、相同价格、同symbol的交易记录
    # 按 transaction_time, code_name, price 分组
    group_cols = ['transaction_time', 'code_name', 'price']

    # 需要求和的数值字段
    sum_cols = ['quantity', 'amount', 'total_fee', 'change_amount']

    # 需要保留第一个值的字段（这些字段在相同交易中应该是相同的）
    first_cols = ['account_name', 'account_number', 'category', 'market',
                  'direction', 'settlement_date', 'currency']

    # 分组聚合
    aggregated = df.groupby(group_cols).agg({
        **{col: 'sum' for col in sum_cols},  # 求和
        **{col: 'first' for col in first_cols}  # 取第一个值
    }).reset_index()

    # 按交易时间排序
    aggregated = aggregated.sort_values('transaction_time')

    # 将 DataFrame 转换为字典列表，然后创建 Pydantic 模型实例
    records_dict = aggregated.to_dict('records')
    records = [TransactionRecord(**record) for record in records_dict]

    return records


def parse_all_yearly_files(directory_path: str = 'example', pattern: str = '*_年度账单_*.xlsx') -> List[TransactionRecord]:
    """
    解析目录中所有的年度交易文件，返回完整的交易序列。

    Args:
        directory_path: 包含年度文件的目录路径
        pattern: 文件匹配模式

    Returns:
        List[TransactionRecord]: 按时间排序的完整交易记录列表
    """
    # 构建完整的文件路径模式
    full_pattern = os.path.join(directory_path, pattern)

    # 查找所有匹配的文件
    files = glob.glob(full_pattern)

    if not files:
        raise FileNotFoundError(f"在目录 {directory_path} 中没有找到匹配 {pattern} 的文件")

    print(f"发现 {len(files)} 个年度文件:")
    for file in sorted(files):
        print(f"  - {os.path.basename(file)}")

    # 解析所有文件
    all_transactions = []
    for file_path in sorted(files):
        print(f"正在解析 {os.path.basename(file_path)}...")
        try:
            transactions = parse_xlsx_futu(file_path)
            all_transactions.extend(transactions)
            print(f"  ✓ 解析了 {len(transactions)} 条交易记录")
        except Exception as e:
            print(f"  ❌ 解析失败 {os.path.basename(file_path)}: {e}")
            continue

    # 按时间排序所有交易记录
    all_transactions.sort(key=lambda x: x.transaction_time)

    print(f"\n✅ 总共解析了 {len(all_transactions)} 条交易记录")
    print(f"📅 时间范围: {all_transactions[0].transaction_time.date()} 至 {all_transactions[-1].transaction_time.date()}")

    return all_transactions


def save_transaction_sequence(transactions: List[TransactionRecord], output_file: str = 'all_transactions.csv') -> None:
    """
    保存完整的交易序列到CSV文件。

    Args:
        transactions: 交易记录列表
        output_file: 输出文件名
    """
    # 转换为DataFrame
    transactions_dict = [record.dict() for record in transactions]
    df = pd.DataFrame(transactions_dict)

    # 保存到CSV
    df.to_csv(output_file, index=False, encoding='utf-8-sig')
    print(f"💾 完整交易序列已保存到 {output_file}（共 {len(df)} 条记录）")