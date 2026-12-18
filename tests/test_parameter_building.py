"""Tests for generated plugin parameter validation."""

from __future__ import annotations

import pytest
from volatility3.framework.configuration import requirements

from vol3_tui.volatility_service import (
    ParameterError,
    ParameterSpec,
    VolatilityService,
    parameter_initial_value,
    parameter_specs_from_requirements,
    parse_form_values,
)


@pytest.fixture()
def specs():
    return parameter_specs_from_requirements(
        [
            requirements.ModuleRequirement(name="kernel", optional=False, description="kernel"),
            requirements.BooleanRequirement(
                name="verbose", description="verbose output", default=False, optional=True
            ),
            requirements.IntRequirement(name="offset", description="offset", optional=False),
            requirements.ListRequirement(
                name="pids", description="process IDs", element_type=int, optional=True
            ),
            requirements.ChoiceRequirement(
                choices=["json", "text"], name="format", description="output format", optional=True
            ),
            requirements.StringRequirement(
                name="query", description="search text", optional=False
            ),
        ]
    )


def test_parameter_metadata_skips_complex_requirements(specs):
    by_name = {spec.name: spec for spec in specs}
    assert list(by_name) == ["verbose", "offset", "pids", "format", "query"]
    assert "kernel" not in by_name
    assert by_name["offset"].kind == "int"
    assert by_name["offset"].required is True
    assert by_name["query"].required is True
    assert by_name["pids"].kind == "list"
    assert by_name["pids"].element_type == "int"
    assert by_name["verbose"].kind == "bool"
    assert by_name["format"].choices == ("json", "text")
    assert by_name["format"].required is False


def test_parse_form_values_coerces_types_and_omits_blanks(specs):
    parsed = parse_form_values(
        specs,
        {
            "verbose": "true",
            "offset": "0x1000",
            "pids": "1, 2;3",
            "format": "json",
            "query": "cmd.exe",
            "not_a_requirement": "ignored",
        },
    )
    assert parsed == {
        "verbose": True,
        "offset": 4096,
        "pids": [1, 2, 3],
        "format": "json",
        "query": "cmd.exe",
    }

    optional_omitted = parse_form_values(
        specs,
        {"verbose": "", "offset": "7", "pids": "", "format": None, "query": "x"},
    )
    assert optional_omitted == {"offset": 7, "query": "x"}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("offset", "not-an-int"),
        ("pids", "1,two"),
        ("format", "xml"),
        ("verbose", "maybe"),
    ],
)
def test_parse_form_values_reports_bad_values(specs, name, value):
    data = {"offset": "1", "query": "x", "format": "json", "pids": "1"}
    data[name] = value
    with pytest.raises(ParameterError):
        parse_form_values(specs, data)


def test_required_fields_cannot_be_missing(specs):
    with pytest.raises(ParameterError, match="offset"):
        parse_form_values(specs, {"query": "x"})
    with pytest.raises(ParameterError, match="query"):
        parse_form_values(specs, {"offset": "1"})
    with pytest.raises(ParameterError, match="offset"):
        parse_form_values(specs, {"offset": "  ", "query": "x"})


def test_string_lists_preserve_spaces_but_numeric_lists_can_use_whitespace():
    string_list = ParameterSpec(
        name="names",
        kind="list",
        description="names",
        element_type="str",
        optional=True,
    )
    int_list = ParameterSpec(
        name="pids",
        kind="list",
        description="pids",
        element_type="int",
        optional=True,
    )
    assert parse_form_values(
        [string_list], {"names": "first process, second process"}
    ) == {"names": ["first process", "second process"]}
    assert parse_form_values([int_list], {"pids": "1 2\t3"}) == {
        "pids": [1, 2, 3]
    }


def test_list_length_constraints_are_checked():
    spec = ParameterSpec(
        name="pids",
        kind="list",
        description="pids",
        required=True,
        element_type="int",
        min_elements=2,
        max_elements=2,
    )
    with pytest.raises(ParameterError, match="至少"):
        parse_form_values([spec], {"pids": "1"})
    with pytest.raises(ParameterError, match="最多"):
        parse_form_values([spec], {"pids": "1,2,3"})
    assert parse_form_values([spec], {"pids": "1,2"}) == {"pids": [1, 2]}


def test_initial_values_are_form_friendly():
    assert parameter_initial_value(
        ParameterSpec(name="v", kind="bool", description="", optional=True, default=None)
    ) is False
    optional_choice = ParameterSpec(
        name="mode", kind="choice", description="", optional=True, default=None, choices=("a",)
    )
    assert parameter_initial_value(optional_choice) is None
    list_spec = ParameterSpec(
        name="pids", kind="list", description="", optional=True, default=[1, 2]
    )
    assert parameter_initial_value(list_spec) == ["1", "2"]


def test_real_windows_plugin_parameters_come_from_volatility():
    service = VolatilityService()
    specs = service.parameter_specs("windows.pslist.PsList")
    by_name = {spec.name: spec for spec in specs}
    assert "kernel" not in by_name
    assert {"physical", "pid", "dump"} <= set(by_name)
    assert by_name["pid"].kind == "list"
    assert by_name["dump"].kind == "bool"
    assert by_name["pid"].optional is True
