"""Money parsing and formatting ported from the reference app."""

import pytest

from ai_ledger.money import currency, decimal_string, formatted, minor_units


def test_minor_units_accepts_everyday_forms():
    assert minor_units("35") == 3500
    assert minor_units("¥1,234.5") == 123450
    assert minor_units("12元") == 1200
    assert minor_units("8块钱") == 800
    assert minor_units(" 3.5 ") == 350
    assert minor_units(35.1) == 3510
    assert minor_units(2) == 200
    assert minor_units("0.01") == 1


@pytest.mark.parametrize(
    "raw, message",
    [
        ("", "请输入金额"),
        ("   ", "请输入金额"),
        ("abc", "金额格式不正确"),
        ("NaN", "金额格式不正确"),
        ("Infinity", "金额格式不正确"),
        ("True", "金额格式不正确"),
        ("0", "金额必须大于 0"),
        ("-5", "金额必须大于 0"),
        ("1.234", "人民币金额最多保留两位小数"),
        ("1e30", "金额超出可记账范围"),
    ],
)
def test_minor_units_rejects_bad_input(raw, message):
    with pytest.raises(ValueError, match=message):
        minor_units(raw)


def test_formats_follow_the_zh_cn_locale():
    assert formatted(320000) == "3,200"
    assert formatted(1850) == "18.50"
    assert formatted(1850, signed="expense") == "−18.50"
    assert formatted(1850, signed="income") == "+18.50"
    assert formatted(123456789) == "1,234,567.89"
    assert currency(1_800_000) == "¥18,000.00"
    assert currency(1850) == "¥18.50"
    assert decimal_string(1850) == "18.5"
    assert decimal_string(3200) == "32"
    assert decimal_string(1000) == "10"
