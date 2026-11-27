"""Mobile chart drawer must leave its controls reachable by real pointer clicks."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.chart.measure_chart_interactions import main, ROOT


def checks(page,sockets,rows,result):
    page.set_viewport_size({'width':390,'height':844})
    result['mobile_layout']=page.evaluate("""[...document.querySelectorAll('.chart-panel,.shell-header,.shell-workbench,.shell-side,.shell-side-heading,.shell-right-rail')].map(e=>({className:e.className,rect:e.getBoundingClientRect().toJSON(),position:getComputedStyle(e).position,rows:getComputedStyle(e).gridTemplateRows,columns:getComputedStyle(e).gridTemplateColumns}))""")
    toggle=page.get_by_label('Çizimleri göster veya gizle',exact=True)
    # main() opens this drawer before handing over the page.
    assert toggle.get_attribute('aria-expanded')=='true'
    toggle.click(timeout=3000)
    assert toggle.get_attribute('aria-expanded')=='false'
    toggle.click(timeout=3000)
    page.get_by_label('Yan paneli kapat',exact=True).click(timeout=3000)
    assert toggle.get_attribute('aria-expanded')=='false'
    page.wait_for_timeout(200)
    chart=page.locator('.chart-host').bounding_box()
    assert chart and chart['width']>=300 and chart['height']>200
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    page.screenshot(path=str(ROOT/'reports/chart-mobile-20261120.png'))
    result['mobile']={'width':390,'height':844,'chart':chart,'drawer_toggle_and_close_clickable':True,'horizontal_overflow':False}


if __name__=='__main__':
    raise SystemExit(main(checks,report_name='chart-interaction-mobile-20261120.json'))
