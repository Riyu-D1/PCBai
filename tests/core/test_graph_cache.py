"""Tests for the memoized design-graph cache used by long-running servers."""

import time

import pytest

from pcbai_core.graph.build import cached_design_graph, invalidate_design_graph_cache
from pcbai_core.kicad.project import open_project


@pytest.fixture(autouse=True)
def clear_cache():
    invalidate_design_graph_cache()
    yield
    invalidate_design_graph_cache()


def test_cache_hit_returns_same_object(project_dir):
    project = open_project(project_dir)
    first = cached_design_graph(project)
    second = cached_design_graph(project)
    assert first is second


def test_cache_invalidates_on_pcb_change(project_dir):
    project = open_project(project_dir)
    first = cached_design_graph(project)
    time.sleep(0.01)
    pcb = project.pcb_path
    pcb.write_bytes(pcb.read_bytes())
    # force a distinct mtime even on coarse filesystems
    import os

    os.utime(pcb, ns=(pcb.stat().st_atime_ns, pcb.stat().st_mtime_ns + 1_000_000))
    second = cached_design_graph(project)
    assert first is not second
    assert set(second.components) == set(first.components)


def test_cache_invalidates_on_schematic_change(project_dir):
    project = open_project(project_dir)
    first = cached_design_graph(project)
    sch = project.sch_path
    data = sch.read_bytes()
    sch.write_bytes(data)
    import os

    os.utime(sch, ns=(sch.stat().st_atime_ns, sch.stat().st_mtime_ns + 1_000_000))
    second = cached_design_graph(project)
    assert first is not second


def test_invalidate_drops_entries(project_dir):
    project = open_project(project_dir)
    first = cached_design_graph(project)
    invalidate_design_graph_cache()
    second = cached_design_graph(project)
    assert first is not second


def test_cache_keyed_per_project(project_dir, tmp_path):
    import shutil

    other = tmp_path / "copy"
    shutil.copytree(project_dir, other)
    first = cached_design_graph(open_project(project_dir))
    second = cached_design_graph(open_project(other))
    assert first is not second
    assert cached_design_graph(open_project(project_dir)) is first
