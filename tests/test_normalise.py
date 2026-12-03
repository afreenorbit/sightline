import pytest

from sightline.perception import normalise as N

NUM = [
    ("C16", "rated_current_a", {16.0}), ("16A", "rated_current_a", {16.0}), ("In 40 A", "rated_current_a", {40.0}),
    ("6000", "breaking_capacity_ka", {6.0}), ("10kA", "breaking_capacity_ka", {10.0}), ("6 kA", "breaking_capacity_ka", {6.0}),
    ("62.5 kVA", "rated_power_kva", {62.5}), ("20 kVA", "rated_power_kva", {20.0}), ("1000kVA", "rated_power_kva", {1000.0}),
    ("7.5 kW", "rated_power_kw", {7.5}), ("50 kW", "rated_power_kw", {50.0}),
    ("1.1 kV", "rated_voltage_v", {1100.0}), ("415 V", "rated_voltage_v", {415.0}), ("230/400V~", "rated_voltage_v", {230.0, 400.0}),
    ("30mA", "residual_current_ma", {30.0}), ("300 mA", "residual_current_ma", {300.0}),
    ("50 Hz", "frequency_hz", {50.0}), ("100 TR", "cooling_capacity_tr", {100.0}), ("1500 RPM", "speed_rpm", {1500.0}),
]


@pytest.mark.parametrize("text,field,values", NUM)
def test_parse_numeric(text, field, values):
    assert N.parse_numeric(text, field).values == values


def test_voltage_range():
    v = N.parse_numeric("380-415", "rated_voltage_v")
    assert (v.lo, v.hi) == (380.0, 415.0) and v.contains(400) and not v.contains(440)


def test_unparseable_is_not_ok():
    assert not N.parse_numeric("abc", "rated_current_a").ok
    assert not N.parse_numeric(None, "rated_current_a").ok


@pytest.mark.parametrize("text,n", [("3 PH", 3), ("SINGLE PHASE", 1), ("3~", 3), ("1 phase", 1), ("three phase", 3)])
def test_phases(text, n):
    assert N.parse_phases(text) == n


@pytest.mark.parametrize("text,n", [("4P", 4), ("TP", 3), ("1P", 1), ("2 pole", 2), ("DP", 2)])
def test_poles(text, n):
    assert N.parse_poles(text) == n


@pytest.mark.parametrize("text,curve,amps", [("C16", "C", 16.0), ("B32", "B", 32.0), ("D63", "D", 63.0)])
def test_trip_curve(text, curve, amps):
    assert N.parse_trip_curve(text) == (curve, amps)


@pytest.mark.parametrize("text,ip", [("IP55", (5, 5)), ("IP 54", (5, 4)), ("ip20", (2, 0))])
def test_ip(text, ip):
    assert N.parse_ip(text) == ip


@pytest.mark.parametrize("a,b", [("KG1-62.5WS", "KG1 62.5 WS"), ("5SL6116-7", "5SL6116 7"), ("30XW-352", "30XW352")])
def test_norm_model_ignores_punctuation(a, b):
    assert N.norm_model(a) == N.norm_model(b)


@pytest.mark.parametrize("a,b", [("5SL6II6-7", "5SL6116-7"), ("S2O1", "S201"), ("B8-5", "88-S")])
def test_confusion_equal(a, b):
    assert N.confusion_equal(a, b)


def test_confusables_are_not_plain_equal():
    assert N.norm_model("5SL6II6-7") != N.norm_model("5SL6116-7")


@pytest.mark.parametrize("text,cml,valid", [("CM/L-9100004521", "CM/L-9100004521", True), ("9100004521", "CM/L-9100004521", True),
                                            ("CM/L-12", "CM/L-12", False), (None, None, False)])
def test_parse_cml(text, cml, valid):
    assert N.parse_cml(text) == (cml, valid)
