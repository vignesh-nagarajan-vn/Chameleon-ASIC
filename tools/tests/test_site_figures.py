"""Every figure of docs/images has a place on the website, and only once."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_every_figure_has_a_place():
    spec = importlib.util.spec_from_file_location('playground_site', ROOT / 'playground/site.py')
    site = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(site)
    placed = [name + '.svg' for section in site.SECTIONS for name in section[-1]]
    assert len(placed) == len(set(placed))
    drawn = {p.name for p in (ROOT / 'docs/images').glob('*.svg')}
    assert drawn - site.SKIP == set(placed) - site.SKIP
