from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
root=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
with sync_playwright() as pw:
    browser=pw.chromium.launch()
    for width in (320,360,390,414,768,820,1024,1280,1440,1920):
        for theme in ("light","dark"):
            page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme)
            for name in ("painel","retrospectiva","auditoria"):
                page.goto((root/(name+".html")).as_uri())
                assert page.locator("h1").count()==1
                assert page.locator('meta[name="robots"]').get_attribute("content")=="noindex,nofollow"
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),(width,theme,name)
                assert page.locator("table").count()>0
                page.screenshot(path=str(out/f"{width}-{theme}-{name}.png"))
            page.goto((root/"r38.html").as_uri());assert "Aguardando" in page.locator("main").inner_text()
            page.close()
    browser.close()
print("20 viewport/theme combinations; 60 screenshots; R38 preview also checked")
