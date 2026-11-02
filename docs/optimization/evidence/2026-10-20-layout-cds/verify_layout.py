"""B73 chr4:55 browser layout probe; run after opening the app with agent-browser.

Arguments: CDP URL, label (before/after). Artifacts go to .tool-tmp. UI input
is synthetic except the explicit CDP keyboard checks; this is not an INP test.
"""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "docs/optimization/evidence/2026-10-20-round52-inp-50windows"))
from cdp_client import open_page_session, parse_cdp_url


async def main():
    cdp, _ = await open_page_session(parse_cdp_url(sys.argv[1]), prefer="127.0.0.1:8000")
    async with cdp:
        await cdp.send("Emulation.setDeviceMetricsOverride", {"width": 1742, "height": 1164, "deviceScaleFactor": 1, "mobile": False})
        await cdp.evaluate('''window.wf=async(fn)=>{for(let i=0;i<600;i++){let v;try{v=fn()}catch{}if(v)return v;await new Promise(r=>setTimeout(r,200))}throw Error('wait timeout')};''')
        await cdp.evaluate('''(async()=>{
            await wf(()=>document.querySelector('#design-sequence'));
            const expand=document.querySelector('[aria-label="展开导航栏"]');if(expand)expand.click();
            document.querySelector('[aria-label="参考模板"]').click();
            (await wf(()=>[...document.querySelectorAll('[role=option]')].find(x=>/b73/i.test(x.textContent)))).click();
            const sw=document.querySelector('[aria-label="按染色体坐标设计"]');if(sw.getAttribute('aria-checked')!=='true')sw.click();
            (await wf(()=>document.querySelector('#coordinate-seqid'))).click();
            (await wf(()=>[...document.querySelectorAll('[role=option]')].find(x=>x.textContent.trim()==='chr4'))).click();
            const p=document.querySelector('#coordinate-position');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(p,'55');p.dispatchEvent(new Event('input',{bubbles:true}));p.dispatchEvent(new Event('change',{bubbles:true}));
            await new Promise(r=>setTimeout(r,300));
            (await wf(()=>[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='提取区域'&&!x.disabled))).click();
            await wf(()=>document.querySelector('[aria-label="图谱窗口"]'));
            await wf(()=>document.querySelector('#design-sequence').value.length>500);
        })()''')
        await cdp.evaluate('''wf(()=>![...document.querySelectorAll('[role=status]')].some(x=>/加载中/.test(x.textContent)))''')
        results = []
        for width in [1742, 1280, 768, 390]:
            await cdp.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": 1164, "deviceScaleFactor": 1, "mobile": False})
            await cdp.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
            results.append(await cdp.evaluate('''(()=>{
                const controls=[...document.querySelectorAll('[role=combobox]')].filter(x=>['图谱窗口','注释类型','每页条数'].includes(x.getAttribute('aria-label'))).map(x=>{const r=x.getBoundingClientRect(),p=x.parentElement.getBoundingClientRect();return {label:x.getAttribute('aria-label'),height:r.height,parentHeight:p.height,overflow:Math.max(0,r.bottom-p.bottom),width:r.width}});
                const stats=[...document.querySelectorAll('[class*="font-mono"]')].filter(x=>/bp · GC|chr4:/.test(x.textContent)&&x.children.length===0).map(x=>({text:x.textContent,missing:x.scrollWidth-x.clientWidth}));
                return {viewport:innerWidth,pageOverflow:Math.max(0,document.documentElement.scrollWidth-innerWidth),controls,stats};})()'''))
            await cdp.screenshot(str(Path.cwd() / f".tool-tmp/layout-{sys.argv[2]}-{width}.png"))
        if sys.argv[2] != "before":
            for result in results:
                assert len(result["controls"]) == 3 and len(result["stats"]) == 2
                assert result["pageOverflow"] == 0
                assert all(x["overflow"] == 0 for x in result["controls"])
                assert all(x["missing"] == 0 for x in result["stats"])
        Path(f".tool-tmp/layout-{sys.argv[2]}.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
        await cdp.send("Emulation.setDeviceMetricsOverride", {"width": 1280, "height": 1164, "deviceScaleFactor": 1, "mobile": False})
        await cdp.evaluate('''document.querySelector('[aria-label="图谱窗口"]').focus()''')
        await cdp.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "ArrowDown", "code": "ArrowDown", "windowsVirtualKeyCode": 40})
        assert await cdp.evaluate('''document.querySelector('[aria-label="图谱窗口"]').getAttribute('aria-expanded')==='true' ''')
        await cdp.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27})
        assert await cdp.evaluate('''document.activeElement===document.querySelector('[aria-label="图谱窗口"]')''')
        await cdp.evaluate('''document.querySelector('[aria-label="Switch to English"]').click()''')
        await cdp.evaluate('''wf(()=>document.querySelector('[aria-label="Annotation type"]')).then(()=>true)''')
        await cdp.evaluate('''document.querySelector('[aria-label="Toggle theme"]').click()''')
        await cdp.screenshot(str(Path.cwd() / ".tool-tmp/layout-en-theme.png"))
        english = await cdp.evaluate('''(()=>{const controls=['Genome context window','Records per page','Annotation type'].map(label=>{const el=document.querySelector(`[aria-label="${label}"]`);const r=el.getBoundingClientRect(),card=el.closest('.overflow-hidden').getBoundingClientRect();return {label,height:r.height,overflow:el.scrollWidth-el.clientWidth,cardOverflow:Math.max(0,r.right-card.right)}});return {controls,dark:document.documentElement.classList.contains('dark')}})()''')
        assert all(x["height"] == 32 and x["overflow"] == 0 and x["cardOverflow"] == 0 for x in english["controls"])
        Path(".tool-tmp/layout-interactions.json").write_text(json.dumps({"english_theme": english, "keyboard": "open/Escape/focus passed"}, indent=2))
        print(json.dumps(results, ensure_ascii=False, indent=2))


asyncio.run(main())
