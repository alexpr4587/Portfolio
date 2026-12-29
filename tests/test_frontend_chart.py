import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SERIES_JS = ROOT / "frontend" / "js" / "components" / "series.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required for frontend unit tests")
def test_chart_prefers_indexed_twr_series_and_falls_back_to_value():
    script = f"""
      import {{ cleanSeries }} from {json.dumps(SERIES_JS.as_uri())};
      const points = [
        {{ date: "2026-01-03", value: 123456.78, index: 105.5 }},
        {{ date: "2026-01-01", value: 100000, index: 100 }},
        {{ date: "2026-01-02", value: 102.25 }},
        {{ date: "bad", value: 1 }},
      ];
      const cleaned = cleanSeries(points);
      if (cleaned.length !== 3) throw new Error(JSON.stringify(cleaned));
      if (cleaned[0].value !== 100 || cleaned[2].value !== 105.5) throw new Error(JSON.stringify(cleaned));
      if (cleaned[1].value !== 102.25) throw new Error(JSON.stringify(cleaned));
      console.log("ok");
    """
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "ok" in result.stdout
