// Optional offline browser test. Requires a local playwright-core and Chromium.
const {chromium} = require("playwright-core");
const fs = require("node:fs");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const assert = require("node:assert/strict");
const input = process.argv[2] || "data/research/phase9d1_review/review.html";
const url = pathToFileURL(path.resolve(input)).href;
const expect = JSON.parse(fs.readFileSync("data/research/phase9d1_clusters/annotations.json", "utf8"));
const ordered = expect.windows.flatMap((w,i)=>w.entries.map(p=>[i,p.rank,p.xy,p.reason,p.baseline,p.added,p.water_priority]));
const target=ordered.filter(p=>p[4]).map(p=>[p[0],p[1]]);
assert.equal(ordered.length,4513);
assert.equal(target.length,115);
async function run(){
 const browser=await chromium.launch({
   executablePath:process.env.CHROME_PATH,headless:true,
   args:["--disable-background-networking","--no-first-run","--disable-extensions"]
 });
 try {
   const page=await browser.newPage({viewport:{width:1340,height:900},acceptDownloads:true});
   const errors=[];
   page.on("pageerror",e=>errors.push(e.message));
   page.on("console",m=>{if(m.type()==="error") errors.push(m.text());});
   await page.route(/^https?:/,async route=>{errors.push("external URL");await route.abort();});
   await page.context().setOffline(true);
   await page.goto(url);
   await page.locator("main").waitFor();
   const rows=await page.evaluate(()=>JSON.parse(document.getElementById("packet").textContent).windows.flatMap(
     (w,i)=>w.entries.map(p=>[i,p.rank,p.xy,p.reason,p.baseline,p.added,p.water_priority])
   ));
   assert.deepEqual(rows,ordered);
   console.log("All 4,513 identities, ranks, coordinates and memberships match the private source.");
   const tested=await page.evaluate(()=>{
     const $=id=>document.getElementById(id);
     const select=(id,value)=>{const e=$(id);e.value=value;e.dispatchEvent(new Event("change"));};
     const require=(v,why)=>{if(!v) throw Error(why);};
     const data=JSON.parse($("packet").textContent);
     const rows=data.windows.flatMap((w,i)=>w.entries.map(p=>({...p,win:i})));
     const seen=new Set();
     for(const scope of ["all","rule","existing"]){
       select("scope",scope);
       const wanted=rows.filter(p=>scope==="all"||p.baseline||(scope==="rule"&&p.added));
       let n=0;
       const wins=[...$("window").options].map(o=>o.value);
       for(const win of wins){
         select("window",win);
         for(const opt of $("choice").options){
           const p=wanted[n];
           require(+opt.value===n && opt.text.startsWith("Rank "+(p.rank+1)),"rank option");
           n++;
         }
       }
       require(n===wanted.length,"incomplete selector list");
     }
     select("window","0");
     const base=rows.filter(p=>p.baseline);
     for(let i=0;i<base.length;i++){
       const p=base[i], ctx=data.contexts[p.context-1];
       require($("win").textContent==="Window "+String(p.win+1).padStart(2,"0"),"window mismatch");
       const rank="Rank "+(p.rank+1)+" of "+data.windows[p.win].entries.length;
       require($("rank").textContent===rank && +$("choice").value===i,"rank changed");
       require(JSON.stringify([...$("members").children].map(b=>+b.textContent.slice(1)-1))===JSON.stringify(ctx.ranks),"group membership");
       const [x,y,n]=ctx.box;
       require(x>=0 && y>=0 && x+n<=512 && y+n<=512 &&
               p.xy[0]-x>=30 && p.xy[1]-y>=30 && x+n>p.xy[0]+30 && y+n>p.xy[1]+30,"clipped view");
       const member=$("members").querySelector('[aria-current="true"]');
       require(member.textContent==="#"+(p.rank+1),"active marker mismatch");
       if(!seen.has(p.context)){
         for(const r of ctx.ranks){
           [...$("members").children].find(b=>b.textContent==="#"+(r+1)).click();
           require($("rank").textContent.startsWith("Rank "+(r+1)+" of "),"member unreachable");
         }
         [...$("members").children].find(b=>b.textContent==="#"+(p.rank+1)).click();
       }
       seen.add(p.context);
       const before=$("zoomHH").toDataURL();
       $("individual").click();
       require($("members").children.length===1 && $("rank").textContent===rank &&
               before===$("zoomHH").toDataURL(),"changed fixed zoom");
       $("grouped").click();
       if(i<114) $("next").click();
     }
     require($("next").disabled && seen.size===46,"unexpected end");
     const addition=rows.filter(p=>p.baseline||p.added).findIndex(p=>p.added);
     select("scope","rule");
     select("window",[...$("window").options].map(o=>+o.value).filter(n=>n<=addition).at(-1));
     select("choice",addition);
     require($("badge").textContent==="Rule 50 addition","added peak unavailable");
     select("scope","all");
     require($("badge").textContent==="Rule 50 addition","lost active rank");
     return seen.size;
   });
   assert.equal(tested,46);
   console.log("All three rank lists, 46 frames, 115 individual member buttons and both viewing modes passed.");
   await page.selectOption("#scope","existing");
   await page.selectOption("#window","0");
   const most=await page.evaluate(()=>{
     const ctx=JSON.parse(document.getElementById("packet").textContent).contexts;
     const large=ctx.reduce((a,b)=>a.ranks.length>b.ranks.length?a:b);
     const p=JSON.parse(document.getElementById("packet").textContent).windows.flatMap((w,i)=>w.entries.map(e=>({...e,win:i}))).filter(e=>e.baseline);
     return p.findIndex(e=>e.context===large.id);
   });
   await page.evaluate(i=>{
     const e=document.getElementById("window");
     e.value=[...e.options].map(o=>+o.value).filter(n=>n<=i).at(-1);
     e.dispatchEvent(new Event("change"));
     const c=document.getElementById("choice"); c.value=i;c.dispatchEvent(new Event("change"));
   },most);
   const picked=await page.evaluate(()=>{
     const packet=JSON.parse(document.getElementById("packet").textContent);
     const ctx=packet.contexts.find(g=>g.ranks.length===20);
     const rank=ctx.ranks.at(-1);
     const [x,y,n]=ctx.box;
     const [u,v]=packet.windows[ctx.window].entries[rank].xy;
     const canvas=document.getElementById("hh"), rect=canvas.getBoundingClientRect();
     canvas.dispatchEvent(new MouseEvent("click",{clientX:rect.left+(u-x+.5)*rect.width/n,
        clientY:rect.top+(v-y+.5)*rect.height/n}));
     return document.getElementById("rank").textContent.startsWith("Rank "+(rank+1)+" of ");
   });
   assert.ok(picked,"cannot select a group marker");
   for(const width of [1340,980,760,390]){
     await page.setViewportSize({width,height:900});
     const ok=await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
       [...document.querySelectorAll("canvas")].every(c=>c.offsetWidth>90 && Math.abs(c.offsetWidth-c.offsetHeight)<2));
     assert.equal(ok,true,"overflow or distorted canvas at width "+width);
     if(process.env.MOCK_VIEW && (width===1340 || width===390)){
       await page.screenshot({path:path.join(process.env.MOCK_VIEW,"layout-"+width+".png"),fullPage:true,
         mask:[page.locator("canvas"),page.locator("#rank"),page.locator("#win"),page.locator("#members"),page.locator("#browse select"),page.locator("#position"),page.locator("#scale")],maskColor:"#566467"});
     }
   }
   console.log("Largest group fits at four viewport widths. All image requests stayed offline.");
   await page.setViewportSize({width:1220,height:840});
   const readSummary=async()=>{
      const waiting=page.waitForEvent("download",{timeout:10000});
      await page.getByText("Save summary",{exact:true}).click();
      const download=await waiting;
      const s=JSON.parse(fs.readFileSync(await download.path(),"utf8"));
      assert.deepEqual(Object.keys(s).sort(),["schema","source","mode","complete","assigned","checked","skipped","unvisited","pauses","activeSeconds"].sort());
      return s;
   };
   for(const mode of ["grouped","individual"]){
     await page.goto("about:blank");
     await page.goto(url+"#"+mode);
     await page.getByText("Start review",{exact:true}).click();
     assert.equal(await page.locator("#browse").isVisible(),false);
     await page.evaluate(()=>window.dispatchEvent(new Event("blur")));
     await page.getByText("Resume",{exact:true}).click();
     const walk=await page.evaluate(()=>{
       const $=id=>document.getElementById(id);
       const path=[];
       for(let i=0;i<115;i++){
         if(!$("grouped").disabled || !$("individual").disabled || $("members").querySelector("button:enabled")) throw Error("unlocked queue");
         path.push([+$("win").textContent.slice(7)-1,+$("rank").textContent.split(" ")[1]-1]);
         $(i%17===0?"skip":"check").click();
       }
       return path;
     });
     assert.deepEqual(walk,target);
     const s=await readSummary();
     assert.ok(s.complete && s.checked===108 && s.skipped===7 && s.unvisited===0 && s.pauses===1 && s.mode===mode && s.activeSeconds>0);
     await page.getByText("Return to browsing",{exact:true}).click();
   }
   await page.locator("#trial").click();
   await page.getByText("Start review",{exact:true}).click();
   await page.keyboard.press("c");
   await page.keyboard.press("s");
   await page.keyboard.press("p");
   await page.getByText("End early",{exact:true}).click();
   const s=await readSummary();
   assert.ok(!s.complete && s.checked===1 && s.skipped===1 && s.unvisited===113 && s.pauses===1);
   assert.deepEqual(errors,[]);
   console.log("Both simulated 115-marker walks preserved order. Focus pause, skips, early end and local summaries passed.");
   console.log("Test responses were discarded. No reader results were collected.");
 } finally { await browser.close(); }
}
run().catch(e=>{console.error(e.message.slice(0,700));process.exitCode=1;});
