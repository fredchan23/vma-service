"""The FAULTS registry (REQ-FLT-01) and the empty case of REQ-FLT-02.

The registry is the one place fault names are defined; `parse` checks a comma-separated value
against it. Tests that need names use their own small registry, so they stay valid as flags are
added to the real one.
"""

import pytest

from app import faults

REGISTRY = {"alpha": "first planted defect", "beta": "second planted defect"}


@pytest.mark.req("REQ-FLT-02")
@pytest.mark.parametrize("raw", ["", " ", "  ,  ", ",", None])
def test_empty_means_no_faults(raw):
    assert faults.parse(raw, REGISTRY) == frozenset()


@pytest.mark.req("REQ-FLT-01")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("alpha", {"alpha"}),
        ("alpha,beta", {"alpha", "beta"}),
        (" alpha , beta ", {"alpha", "beta"}),
        ("beta,alpha,beta", {"alpha", "beta"}),
        ("alpha,", {"alpha"}),
    ],
)
def test_names_are_comma_separated_trimmed_and_deduplicated(raw, expected):
    assert faults.parse(raw, REGISTRY) == expected


@pytest.mark.req("REQ-FLT-01")
@pytest.mark.parametrize("raw", ["bogus", "alpha,bogus", "ALPHA", "alpha beta", "alpha;beta"])
def test_an_unknown_name_is_an_error_that_names_it(raw):
    with pytest.raises(faults.UnknownFault) as raised:
        faults.parse(raw, REGISTRY)
    assert "bogus" in str(raised.value) or raw.split(",")[-1].strip() in str(raised.value)


@pytest.mark.req("REQ-FLT-01")
def test_the_error_lists_the_known_names():
    with pytest.raises(faults.UnknownFault, match="alpha, beta"):
        faults.parse("bogus", REGISTRY)


@pytest.mark.req("REQ-FLT-01")
def test_every_registered_fault_has_a_description():
    assert all(desc.strip() for desc in faults.REGISTRY.values())


@pytest.mark.req("REQ-FLT-02")
def test_with_the_variable_unset_nothing_is_enabled(monkeypatch):
    monkeypatch.setattr(faults, "REGISTRY", REGISTRY)
    monkeypatch.delenv("FAULTS", raising=False)
    assert faults.active() == frozenset()
    assert not any(faults.enabled(name) for name in faults.REGISTRY)


@pytest.mark.req("REQ-FLT-02")
def test_with_the_variable_empty_nothing_is_enabled(monkeypatch):
    monkeypatch.setenv("FAULTS", "")
    assert faults.active() == frozenset()


@pytest.mark.req("REQ-FLT-01")
def test_the_environment_is_read_on_each_call(monkeypatch):
    monkeypatch.setattr(faults, "REGISTRY", REGISTRY)
    monkeypatch.setenv("FAULTS", "alpha")
    assert faults.enabled("alpha")
    assert not faults.enabled("beta")
    monkeypatch.setenv("FAULTS", "")
    assert not faults.enabled("alpha")


@pytest.mark.req("REQ-FLT-01")
def test_asking_about_an_unregistered_name_in_code_is_an_error(monkeypatch):
    monkeypatch.setattr(faults, "REGISTRY", REGISTRY)
    with pytest.raises(faults.UnknownFault):
        faults.enabled("not-registered")


@pytest.mark.req("REQ-FLT-01")
def test_an_unknown_name_in_the_environment_fails_when_read(monkeypatch):
    monkeypatch.setenv("FAULTS", "bogus")
    with pytest.raises(faults.UnknownFault):
        faults.active()
