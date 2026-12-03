import pytest

from sightline.verify import bis, makes, rules


@pytest.mark.parametrize("field,obs,exp,unit,status", [
    ("rated_current_a", "C16", "16", None, "MATCH"),
    ("rated_current_a", "C16", "20", None, "MISMATCH"),
    ("rated_power_kva", "82.5 kVA", "62.5", None, "MISMATCH"),
    ("rated_voltage_v", "1.1", "1100", "kV", "MATCH"),
    ("rated_voltage_v", "230/400V~", "230/400", None, "MATCH"),
    ("breaking_capacity_ka", "6000", "6", None, "MATCH"),
    ("model", "KG1-62.5WS", "KG1-62.5WS", None, "MATCH"),
    ("model", "S201-C16", "S201-C20", None, "MISMATCH"),
    ("phases", "3 PH", "3", None, "MATCH"),
    ("poles", "4P", "2", None, "MISMATCH"),
])
def test_compare(field, obs, exp, unit, status):
    assert rules.compare(field, obs, exp, observed_unit=unit).status == status


def test_confusable_model_is_not_a_match():
    c = rules.compare("model", "5SL6II6-7", "5SL6116-7")
    assert c.status != "MATCH"


@pytest.mark.parametrize("raw,canon", [("SIEMENS", "Siemens"), ("SCHNEIDER ELECTRIC", "Schneider Electric"), ("L&T", "L&T")])
def test_make_canonical(raw, canon):
    assert makes.canonical(raw) == canon


def test_approved_and_unapproved_make(project):
    assert makes.check(project, "mcb", "Siemens").status == "APPROVED_MAKE"
    assert makes.check(project, "mcb", "Havells").status == "UNAPPROVED_MAKE"


def test_lookalike_make_is_unsure_not_approved(project):
    assert makes.check(project, "mcb", "Siemans").status == "UNSURE"


def test_unread_make_is_unsure(project):
    assert makes.check(project, "mcb", None).status == "UNSURE"


def test_approved_make_cites_source(project):
    mk = makes.check(project, "mcb", "ABB")
    ev = mk.evidence[0]
    assert ev.type == "document" and ev.page and ev.row and ev.url and "iitk.ac.in" in ev.url


def test_bis_snapshot_lookup():
    assert bis.lookup("CM/L-9100004521")[2] == "LISTED_ACTIVE"
    assert bis.lookup("CM/L-9999999999")[2] == "NOT_FOUND"       # never "fake": goes to a person
    assert bis.lookup("CM/L-12")[1] is False                      # malformed


def test_bis_wording_never_says_genuine():
    for c in ["CM/L-9100004521", "CM/L-9999999999", "CM/L-12", None]:
        cert = bis.certify("mcb", c, False)
        assert "genuine" not in cert.statement.lower()


def test_isi_required_categories():
    assert bis.isi_required("mcb") and bis.isi_required("rccb") and bis.isi_required("cable")
    assert not bis.isi_required("chiller")
