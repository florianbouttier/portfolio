"""Synthetic Flex archives only. No account data or market access."""

from datetime import date, timedelta
from http.client import IncompleteRead
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest
from app.closing_report import flex, period


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(flex, "settings", SimpleNamespace(ibkr_dir=tmp_path))
    monkeypatch.setattr(flex, "_account_ids", lambda _: {"sample"})
    monkeypatch.setattr(period.fx, "eur_per_usd", lambda _: pytest.fail("Unexpected FX request"))
    monkeypatch.setattr(period.market, "sp500_at", lambda *_: pytest.fail("Unexpected index request"))


def statement(day, owner="sample", control="10", cash=True):
    doc = ET.Element("FlexStatement", accountId=owner, fromDate=str(day), toDate=str(day))
    report = ET.SubElement(doc, "CashReport")
    ET.SubElement(report, "CashReportCurrency", toDate=str(day), currency="BASE_SUMMARY", endingCash=control)
    if cash:
        ET.SubElement(report, "CashReportCurrency", toDate=str(day), currency="EUR", endingCash="10")
    for tag in ("OpenPositions", "Trades", "CorporateActions", "CashTransactions"):
        ET.SubElement(doc, tag)
    return doc


def archive(folder, day, docs):
    root = ET.Element("FlexStatements")
    root.extend(docs)
    ET.ElementTree(root).write(folder / f"flex_statement_{day:%Y%m%d}T120000Z.xml")


def test_more_than_a_year_across_archives_with_revisions_and_a_gap(tmp_path):
    start = date(2023, 5, 1)
    days = [start + timedelta(days=i) for i in range(410)]
    days = [d for d in days if d.weekday() < 5]
    archive(tmp_path, days[100], [statement(d) for d in days[:101]])
    archive(tmp_path, days[-2], [statement(d) for d in days[90:-1]])
    # The latest archive has a hole for this owner and a revision of an overlapping day.
    revision = statement(days[-2])
    revision.set("version", "latest")
    archive(tmp_path, days[-1], [statement(days[-3], "other"), revision, statement(days[-1])])
    found = flex.statements(start, days[-1])
    assert list(found) == days
    assert found[days[-2]].get("version") == "latest"
    assert all(doc.get("accountId") == "sample" for doc in found.values())


def test_pending_close_does_not_read_archives_predating_the_gap(tmp_path):
    first, last = date(2024, 6, 3), date(2024, 6, 4)
    archive(tmp_path, last, [statement(first)])
    # The archive below must never be opened, even when the close is still pending.
    (tmp_path / "flex_statement_20240603T230000Z.xml").write_text("<invalid>")
    t1 = period.midnight(last)
    with pytest.raises(flex.PendingStatement, match="clôture"):
        period.build(t1, t1 + period.DAY, t1 + period.DAY)


def test_missing_initial_and_intermediate_days_fail_closed(tmp_path):
    first, last = date(2024, 6, 3), date(2024, 6, 5)
    archive(tmp_path, last, [statement(last)])
    with pytest.raises(flex.PendingStatement, match="initial"):
        flex.statements(first, last)
    archive(tmp_path, first, [statement(first)])
    t1, t2 = period.midnight(first + period.DAY), period.midnight(last + period.DAY)
    with pytest.raises(flex.PendingStatement, match="intermédiaire"):
        period.build(t1, t2, t2)


def test_duplicate_in_fallback_archive_is_ambiguous(tmp_path):
    first, last = date(2024, 6, 3), date(2024, 6, 4)
    archive(tmp_path, last, [statement(last)])
    archive(tmp_path, first, [statement(first), statement(first)])
    with pytest.raises(ValueError, match="dupliqué"):
        flex.statements(first, last)


@pytest.mark.parametrize("accounts", [set(), {"first", "second"}])
def test_requires_exactly_one_cto(monkeypatch, accounts):
    monkeypatch.setattr(flex, "_account_ids", lambda _: accounts)
    with pytest.raises(ValueError, match="seul compte"):
        flex.statements(date(2024, 1, 2), date(2024, 1, 3))


def test_empty_summary_is_not_a_balance_mismatch():
    day = date(2024, 6, 3)
    with pytest.raises(ValueError, match="rendement indéfini"):
        flex.book(day, statement(day, control="0", cash=False))
    with pytest.raises(ValueError, match="divergent"):
        flex.book(day, statement(day, control="10", cash=False))
    with pytest.raises(ValueError, match="divergent"):
        flex.book(day, statement(day, control="0", cash=True))


def test_supplement_fills_gaps_once_and_never_replaces_archive(tmp_path):
    a, b = date(2026, 12, 30), date(2026, 12, 31)
    archive(tmp_path, b, [statement(a)])
    calls = []

    def fetch():
        calls.append(True)
        root = ET.Element("FlexStatements")
        root.extend([statement(a, control="999"), statement(b, owner="other"), statement(b)])
        return ET.tostring(root, encoding="unicode")

    supplement = flex.Supplement(fetch)
    assert list(flex.statements(a, a, supplement)) == [a]
    assert not calls
    for _ in range(3):
        docs = flex.statements(a, b, supplement)
        assert flex.book(a, docs[a]).cash["EUR"] == 10
        assert docs[b].get("accountId") == "sample"
    assert len(calls) == 1
    assert list(flex.statements(a, b)) == [a]
    with pytest.raises(ValueError, match="compte"):
        supplement.get("other")


@pytest.mark.parametrize("failure", [ValueError("private response"), IncompleteRead(b"private response")])
def test_supplement_rejects_duplicate_days_and_redacts_provider_failures(failure):
    day = date(2026, 12, 31)
    root = ET.Element("FlexStatements")
    root.extend([statement(day), statement(day)])
    with pytest.raises(ValueError, match="dupliqué"):
        flex.statements(day, day, flex.Supplement(lambda: ET.tostring(root, encoding="unicode")))
    calls = []

    def unavailable():
        calls.append(True)
        raise failure

    supplement = flex.Supplement(unavailable)
    for _ in range(3):
        with pytest.raises(flex.PendingStatement) as error:
            flex.statements(day, day, supplement)
        assert "private" not in str(error.value)
    assert len(calls) == 1
