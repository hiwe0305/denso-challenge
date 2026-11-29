"""CPU test of the pure `on_table_b` rule of scripts/g0/tray/on_table_b.py."""

import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType

import pytest
from flywheel_simple.tray.config import TrayConfig
from flywheel_simple.tray.geometry import scene_geometry
from flywheel_simple.tray.jig import JigConfig

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "g0" / "tray" / "on_table_b.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("on_table_b", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


def quat(tilt_deg: float) -> list[float]:
    """[w, x, y, z] of a rotation about x by `tilt_deg`."""
    half = math.radians(tilt_deg) / 2
    return [math.cos(half), math.sin(half), 0.0, 0.0]


@pytest.fixture(scope="module")
def rule() -> tuple[ModuleType, TrayConfig, JigConfig]:
    return load_script(), TrayConfig.load(), JigConfig.load()


def verdict(
    rule: tuple[ModuleType, TrayConfig, JigConfig],
    dx: float,
    dy: float,
    dz: float,
    tilt: float = 0.0,
):  # type: ignore[no-untyped-def]
    mod, cfg, jig = rule
    geo = scene_geometry(cfg)
    bx, by = geo.table_b_center
    pos = [float(bx) + dx, float(by) + dy, geo.table_top_z + dz]
    return mod.on_table_b(cfg, jig, geo, pos, quat(tilt))


def test_centre_low_is_on_b_and_flat(rule) -> None:  # type: ignore[no-untyped-def]
    v = verdict(rule, 0, 0, 0.003)
    assert v.on_b and v.flat and v.on_b_3cm


def test_outside_top_in_x(rule) -> None:  # type: ignore[no-untyped-def]
    assert not verdict(rule, rule[1].table_depth / 2 + 0.01, 0, 0.003).on_b


def test_outside_top_in_y(rule) -> None:  # type: ignore[no-untyped-def]
    assert not verdict(rule, 0, rule[1].table_length / 2 + 0.01, 0.003).on_b


def test_five_cm_above_rests_on_the_guides(rule) -> None:  # type: ignore[no-untyped-def]
    v = verdict(rule, 0, 0, 0.05)
    assert v.on_b and not v.on_b_3cm


def test_tilted_above_tilt_max_is_on_b_not_flat(rule) -> None:  # type: ignore[no-untyped-def]
    v = verdict(rule, 0, 0, 0.003, rule[1].tilt_max_deg + 5)
    assert v.on_b and not v.flat


def test_on_the_guides_tilted_8_deg(rule) -> None:  # type: ignore[no-untyped-def]
    v = verdict(rule, 0, 0, 0.034, 8.0)
    assert v.on_b and v.flat and not v.on_b_3cm


def test_above_guide_top_is_not_on_b(rule) -> None:  # type: ignore[no-untyped-def]
    assert not verdict(rule, 0, 0, 0.07 + 0.001).on_b


def test_below_table_top_beyond_tolerance_is_not_on_b(rule) -> None:  # type: ignore[no-untyped-def]
    assert not verdict(rule, 0, 0, -0.01).on_b
