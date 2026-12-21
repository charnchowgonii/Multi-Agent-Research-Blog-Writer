import pytest

from blog_writer.tools import SourceRegistry

GOOD_ARTICLE = """# AI Scribes Are Changing the Clinic

Hospitals are adopting ambient AI scribes that listen to visits and draft clinical notes,
and early studies report that doctors spend noticeably less time on documentation after
hours when these tools are switched on [1].

Regulators are paying attention as well. New guidance asks vendors to show how their
models were tested and to monitor performance after release, which raises the bar for
products that touch patient care [2, 3].

The risks are real: notes can contain errors that a busy clinician may miss, so most
deployments keep a human reviewer in the loop before anything enters the record [1].

## Sources

1. [Ambient AI scribes study](https://www.example.org/scribes-study/)
2. [Regulator guidance](https://regulator.example.gov/ai-guidance)
3. [Vendor monitoring report](https://news.example.com/monitoring)
"""


@pytest.fixture
def good_article() -> str:
    return GOOD_ARTICLE


@pytest.fixture
def registry() -> SourceRegistry:
    reg = SourceRegistry()
    reg.add("https://example.org/scribes-study", "Ambient AI scribes study")
    reg.add("https://regulator.example.gov/ai-guidance", "Regulator guidance")
    reg.add("https://news.example.com/monitoring", "Vendor monitoring report")
    return reg
