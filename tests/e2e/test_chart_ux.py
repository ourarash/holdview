import json

import pytest
from playwright.sync_api import expect

pytestmark=pytest.mark.e2e_browser


def chart(page):
    page.evaluate('''() => {
      const create=LightweightCharts.createChart;
      window.LightweightCharts={...LightweightCharts,createChart:(...args)=>window.chartUnderTest=create(...args)};
    }''')
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Open trend chart for NVDA',exact=True).click()
    expect(page.get_by_label('Price curve legend',exact=True)).to_be_visible()

    page.wait_for_function('document.querySelector("#chartMount")?.dataset.calculationsReady === "true"')


def test_wheel_scroll_pan_zoom_and_live_mute_legend(browser_page):
    page=browser_page;chart(page)
    result=page.evaluate('''async () => {
      const c=chartUnderTest,m=document.querySelector('#chartMount');
      const before=c.timeScale().getVisibleLogicalRange();
      const vertical=m.dispatchEvent(new WheelEvent('wheel',{deltaY:80,bubbles:true,cancelable:true}));
      const afterVertical=c.timeScale().getVisibleLogicalRange();
      const horizontal=m.dispatchEvent(new WheelEvent('wheel',{deltaX:60,deltaY:1,bubbles:true,cancelable:true}));
      await new Promise(requestAnimationFrame);
      const afterHorizontal=c.timeScale().getVisibleLogicalRange();
      const zoom=m.dispatchEvent(new WheelEvent('wheel',{deltaY:-100,ctrlKey:true,bubbles:true,cancelable:true,clientX:300}));
      await new Promise(requestAnimationFrame);
      const afterZoom=c.timeScale().getVisibleLogicalRange();
      return {before,afterVertical,afterHorizontal,afterZoom,vertical,horizontal,zoom,options:c.options()};
    }''')
    assert result['vertical'] is True and result['horizontal'] is False and result['zoom'] is False
    assert result['options']['handleScale']['mouseWheel'] is False
    assert result['options']['handleScroll']['mouseWheel'] is False
    assert result['options']['handleScale']['pinch'] is True
    assert result['before']==result['afterVertical']
    assert result['before']['from']!=result['afterHorizontal']['from']
    assert result['afterZoom']['to']-result['afterZoom']['from'] < result['afterHorizontal']['to']-result['afterHorizontal']['from']
    expect(page.locator('.chart-scroll-hint')).to_have_class('chart-scroll-hint show')
    page.get_by_role('button',name='Mute SMA 50',exact=True).click()
    expect(page.get_by_role('button',name='Unmute SMA 50',exact=True)).to_be_visible()
    page.get_by_role('button',name='Explain SMA 50 curve',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('from this candle’s closing price')
    assert page.get_by_role('button',name='Close dialog',exact=True).get_attribute('title') is None


def test_studies_presets_fibonacci_and_multiple_panes(browser_page):
    page=browser_page;chart(page)
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    page.get_by_role('button',name='Levels',exact=True).click()
    page.wait_for_function('JSON.parse(document.querySelector("#chartMount")?.dataset.fibLevels||"[]").length===4')
    levels=json.loads(page.locator('#chartMount').get_attribute('data-fib-levels'))
    assert [r['ratio'] for r in levels]==['.236','.382','.500','.618']
    expect(page.get_by_role('button',name='Mute Fib 23.6%',exact=True)).to_be_visible()
    page.locator('.indicator-settings > summary').click()
    expect(page.get_by_role('group',name='Levels & Portfolio Context',exact=True)).to_be_visible()
    page.locator('#pane-rsi').check()
    page.locator('#pane-macd').check()
    page.keyboard.press('Escape')
    expect(page.locator('#indicatorSettings')).to_be_hidden()
    assert page.evaluate('chartUnderTest.panes().length')==4
    expect(page.get_by_label('Indicator legend 1',exact=True)).to_contain_text('RSI')
    expect(page.get_by_label('Indicator legend 2',exact=True)).to_contain_text('MACD')
    page.locator('.indicator-settings > summary').click()
    page.get_by_role('button',name='Reset to defaults',exact=True).click()
    expect(page.get_by_role('button',name='Mute SMA 50',exact=True)).to_be_visible()
    expect(page.get_by_role('button',name='Mute Fib 23.6%',exact=True)).to_have_count(0)
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    page.get_by_role('button',name='Trend',exact=True).click()
    expect(page.locator('#chartSignals')).to_have_attribute('aria-pressed','true')
    expect(page.get_by_label('Indicator pane',exact=True)).to_have_value('macd')


def test_vertical_scroll_passes_through_actual_chart_canvas(browser_page):
    page=browser_page;chart(page)
    page.locator('#chartMount').scroll_into_view_if_needed()
    box=page.locator('#chartMount').bounding_box()
    page.mouse.move(box['x']+min(180,box['width']/2),max(100,min(600,box['y']+100)))
    before=page.locator('.main-area').evaluate('(el)=>el.scrollTop')
    page.mouse.wheel(0,160)
    page.wait_for_function('(before)=>document.querySelector(".main-area").scrollTop>before',arg=before)
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    page.get_by_role('button',name='Trend',exact=True).click()
    expect(page.get_by_label('Price curve legend',exact=True)).to_be_visible()
    page.locator('#chartMount').scroll_into_view_if_needed()
    page.screenshot(path='/tmp/holdview-chart-ux.png')


def test_chart_toolbar_gauge_wrapping_prices_and_unlabeled_signal_markers(browser_page,app):
    from holdview.store import markdown_record,now
    page=browser_page
    app['store'].write('reviews/legacy-NVDA.md',markdown_record({'kind':'review','ticker':'NVDA','created':now()},
        '# Saved legacy analysis\nThere is a review but no structured verdict.'))
    page.reload();page.set_viewport_size({'width':1440,'height':900})
    page.evaluate('''() => {
      const create=LightweightCharts.createSeriesMarkers;
      window.LightweightCharts={...LightweightCharts,createSeriesMarkers:(series,markers,...args)=>{
        window.lastSignalMarkers=markers;return create(series,markers,...args);
      }};
    }''')
    chart(page)
    expect(page.locator('.signal-conflict')).to_contain_text('verdict not recorded')
    box=page.locator('.chart-tools').bounding_box()
    page.screenshot(path='/tmp/holdview-walkthrough-chart.png',full_page=True)
    assert box['height']<=82,page.locator('.chart-tools').evaluate('''el => [...el.querySelectorAll('.chart-toolbar,.chart-secondary-toolbar,.chart-secondary-toolbar > *,.chart-control-group,.indicator-settings')].map(e=>({c:e.className,box:e.getBoundingClientRect().toJSON()}))''')
    layout=page.evaluate('''() => {
      const wrap=document.querySelector('.chart-with-signal').getBoundingClientRect();
      const chart=document.querySelector('#chartMount').getBoundingClientRect();
      const gauge=document.querySelector('.signal-panel').getBoundingClientRect();
      return {wrapWidth:wrap.width,chartWidth:chart.width,chartBottom:chart.bottom,gaugeTop:gauge.top};
    }''')
    assert abs(layout['wrapWidth']-layout['chartWidth'])<3,layout
    assert layout['gaugeTop']>=layout['chartBottom'],layout
    for value in page.get_by_label('Price curve legend',exact=True).locator('.curve-value').all_text_contents():
        assert __import__('re').fullmatch(r'\$[\d,]+\.\d{2}',value),value
    expect(page.locator('.dial-band-info')).to_contain_text('Weak')
    expect(page.locator('.dial-band-info')).to_contain_text('Mixed')
    expect(page.locator('.dial-band-info')).to_contain_text('Strong')
    page.locator('#chartSignals').click()
    page.wait_for_function('window.lastSignalMarkers?.some(m=>m.shape==="arrowUp" || m.shape==="arrowDown")')
    arrows=page.evaluate('lastSignalMarkers.filter(m=>m.shape==="arrowUp" || m.shape==="arrowDown")')
    assert all(not marker.get('text') for marker in arrows)
    assert len({(str(m['time']),m['position']) for m in arrows})==len(arrows)
    page.get_by_role('button',name='Explain Trend',exact=True).click()
    expect(page.locator('.ui-explanations')).to_contain_text('How it is calculated')
    assert page.locator('.ui-explanations').evaluate('(el)=>el.scrollWidth <= el.clientWidth+1')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.get_by_role('button',name='Explain action for NVDA',exact=True).last.click()
    page.get_by_role('button',name='Open saved review',exact=True).click()
    expect(page.locator('#modal')).not_to_be_visible()
    expect(page.locator('.review-view')).to_contain_text('There is a review but no structured verdict.')
