import { chromium } from "playwright-core";
import { preview } from "vite";
import fs from "node:fs/promises";

const server = await preview({preview:{host:"127.0.0.1",port:0}});

let browser;
try {
  browser = await chromium.launch({channel:process.env.NODE_AI_BROWSER_CHANNEL || "msedge"});
  for (const [name,width,height] of [["desktop",1440,900],["mobile",390,844]]) {
    const page = await browser.newPage({viewport:{width,height}});
    const errors=[];
    page.on("pageerror", e=>errors.push(String(e)));
    page.on("response", r=>{if(r.status()>=400)errors.push(r.url())});
    await page.goto(server.resolvedUrls.local[0]);
    await page.locator("h1").waitFor();
    const spec=JSON.parse(await fs.readFile("src/design.json","utf8"));
    if(spec.starter==="dashboard"){
      await page.getByLabel("New record").fill("Preview record");
      await page.getByRole("button",{name:"Add record"}).click();
      await page.reload();
      if(await page.getByLabel("Edit record").inputValue()!=="Preview record")throw Error("Persistence failed");
      await page.getByRole("button",{name:"Delete"}).click();
    }else if(spec.starter==="portfolio"){
      await page.locator("summary").first().focus();
      await page.keyboard.press("Enter");
      await page.locator("details[open]").first().waitFor();
    }else{
      await page.getByText("Explore features").click();
      if(!page.url().endsWith("#features")) throw Error("Navigation failed");
    }
    const clipped=await page.locator("button,a,input,summary").evaluateAll(nodes=>nodes.some(n=>{
      const r=n.getBoundingClientRect();return r.left<0 || r.right>innerWidth || r.width===0;
    }));
    await page.screenshot({path:name+".png",fullPage:true});
    if(clipped || errors.length || await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))
      throw Error("Viewport check failed: "+name+" "+errors.join(", "));
    await page.close();
  }
}finally{await browser?.close();await new Promise(done=>server.httpServer.close(done))}
