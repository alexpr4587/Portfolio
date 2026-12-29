import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_readme_matches_generator_output():
    build_readme = _load("build_readme", "docs/build_readme.py")
    assert build_readme.render() == (ROOT / "README.md").read_text()


def test_generated_feature_status_documents_match_yaml():
    render_features = _load("render_features", "scripts/render_features.py")
    features = render_features.load_features()
    assert features
    counts = render_features.counts_for(features)
    assert sum(counts.values()) == len(features)
    assert render_features.render_feature_map(features) == render_features.OUT_FILE.read_text()
    assert render_features.render_project_status(features) == render_features.STATUS_FILE.read_text()
