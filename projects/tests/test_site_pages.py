"""Static checks for AIHive Projects pages and main-site navigation."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "site"
P = SITE / "projects"
PAGES = {
    "landing": P / "index.html",
    "catalog": P / "catalog" / "index.html",
    "project": P / "project" / "index.html",
    "company": P / "company" / "index.html",
    "student": P / "student" / "index.html",
    "consultant": P / "consultant" / "index.html",
    "business": P / "business" / "index.html",
}
ASSETS = [
    P / "assets" / "projects.css",
    P / "assets" / "projects.js",
    P / "assets" / "data.js",
    P / "assets" / "matching.js",
    P / "assets" / "i18n.js",
]


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def test_main_nav_has_projects_link():
    html = read(SITE / "index.html")
    nav = html[html.index("<nav>"): html.index("</nav>")]
    assert nav.count('href="/projects/"') == 2  # desktop + mobile


def test_footer_has_projects_link():
    html = read(SITE / "index.html")
    assert 'href="/projects/">AIHive Projects</a>' in html


def test_all_pages_and_assets_exist():
    for name, path in PAGES.items():
        assert path.exists(), name
        html = read(path)
        assert '<meta name="viewport"' in html
        assert "/projects/assets/projects.css" in html
        assert "data.js" in html and "i18n.js" in html and "projects.js" in html
    for asset in ASSETS:
        assert asset.exists(), asset


def test_landing_copy_and_demo_entries():
    text = re.sub(r"<[^>]+>", " ", read(PAGES["landing"]))
    assert "Turn Real Business Challenges into Real Opportunities." in text
    assert "Real Projects. Real Talent. Real Impact." in text
    assert "Explore Projects" in text
    assert "Sponsor a Project" in text
    assert "Join as a Student" in text
    assert "Explore as Company" in text
    assert "Explore as Student" in text
    assert "Explore as AIHiveHQ Consultant" in text
    assert "Not an internship" in text or "not internships" in text.lower()


def test_catalog_has_six_projects_and_filters():
    data = read(P / "assets" / "data.js")
    for pid in ["P001", "P002", "P003", "P004", "P005", "P006"]:
        assert f'id: "{pid}"' in data
    catalog = read(PAGES["catalog"])
    assert 'id="f-skill"' in catalog
    assert 'id="f-duration"' in catalog
    assert 'id="f-target"' in catalog
    assert 'id="f-status"' in catalog


def test_demo_and_fairness_labels():
    blob = "\n".join(read(p) for p in list(PAGES.values()) + ASSETS)
    assert "DEMONSTRATION" in blob or "Demonstration" in blob
    assert "localStorage" in blob
    assert "gender" in blob.lower()
    assert "university prestige" in blob.lower()
    assert "Human approval" in blob or "human approval" in blob.lower()


def test_project_images_bundled():
    data = read(P / "assets" / "data.js")
    for src in re.findall(r"/projects/assets/img/([\w.-]+)", data):
        assert (P / "assets" / "img" / src).exists(), src


def test_no_secrets_in_projects_module():
    files = list(P.rglob("*.html")) + list(P.rglob("*.js")) + list(P.rglob("*.css"))
    files += [ROOT / "projects" / "matching.py", ROOT / "projects" / "__init__.py"]
    for f in files:
        t = read(f)
        assert not re.search(r"sk-[A-Za-z0-9]{10,}|OPENAI_API_KEY|RENDER_API_KEY|rnd_[A-Za-z0-9]{10,}", t), f


def test_business_model_is_illustrative():
    html = read(PAGES["business"]) + read(P / "assets" / "data.js")
    assert "60000" in html or "60,000" in html
    assert "illustrative" in html.lower() or "Illustrative" in html
    assert "not confirmed" in html.lower()


def test_i18n_has_thai_strings():
    i18n = read(P / "assets" / "i18n.js")
    assert "th:" in i18n
    assert "เปลี่ยนความท้าทายทางธุรกิจจริง" in i18n
    assert "แคตตาล็อกโครงการ" in i18n
