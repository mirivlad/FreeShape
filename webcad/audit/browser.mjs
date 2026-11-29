import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import {chromium} from "playwright";

const output=process.argv[2];
assert(output,"Usage: node browser.mjs OUTPUT_DIRECTORY");
await fs.mkdir(output,{recursive:true});
const browser=await chromium.launch({args:["--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader"]});
try{
 const page=await browser.newPage({viewport:{width:1400,height:900}});
 page.setDefaultTimeout(20000);
 const actions=[];
 async function capture(stage){
  await page.screenshot({path:path.join(output,stage+"-web.png")});
  actions.push(stage);
 }
 const cv=page.locator("#sketch-canvas");
 async function pixel(x,y){
  const b=await cv.boundingBox(),t=JSON.parse(await cv.getAttribute("data-transform"));
  return [b.x+t.width/2+(x-t.center[0])*t.scale,b.y+t.height/2-(y-t.center[1])*t.scale];
 }
 async function startSketch(){
  await page.locator('[data-plane="Top"]').click();
  await page.locator("#sketch").click();
  await cv.waitFor({state:"visible"});
 }
 async function documentMenu(id){
  const control=page.locator("#"+id);
  if(!(await control.isVisible()))await control.locator("xpath=ancestor::details[1]/summary").click();
  await control.click();
 }
 async function saveDocument(){
  const download=page.waitForEvent("download");await documentMenu("save");
  return fs.readFile(await (await download).path());
 }
 async function openDocument(filename){
  await page.locator("#file").setInputFiles(filename);
  await page.waitForFunction(()=>document.querySelector("#file").files.length===0);
  assert.equal((await page.locator("#errors").textContent()).trim(),"");
 }
 async function historyCases(){
  await openDocument(path.join(process.env.CAD_EXAMPLES,"bracket.fshape"));
  await volume(22426.812073);
  const row=page.locator('[data-feature="F2"]'),menu=page.locator("#feature-menu"),history={};
  async function record(stage){
   await capture("F-"+stage);
   const errors=[...(await page.locator("#errors").textContent()).matchAll(/^(F\d+):/gm)].map(m=>m[1]).sort();
   history[stage]={volume_mm3:Number(await page.locator("body").getAttribute("data-volume")),errors,
    features:await page.locator("#features [data-feature]").count()};
  }
  async function command(id,stage,answer){
   await row.click({button:"right"});
   await menu.waitFor({state:"visible"});
   await capture("F-"+stage+"-menu");
   if(answer!==undefined)page.once("dialog",dialog=>dialog.accept(answer));
   await menu.locator(`[data-feature-command="${id}"]`).click();
  }
  const name="Bracket base",errors=page.locator("#errors");
  await record("10-history-opened");
  await row.click({button:"right"});
  await menu.waitFor({state:"visible"});
  await page.keyboard.press("ArrowDown");
  assert(await menu.locator('[data-feature-command="rename"]').evaluate(button=>button===document.activeElement));
  await page.keyboard.press("Escape");
  await menu.waitFor({state:"hidden"});
  await command("rename","11-renamed",name);
  await row.getByText(name,{exact:true}).waitFor();
  await record("11-renamed");
  await command("suppress","12-suppressed");
  await row.getByText(name+" (подавлено)",{exact:true}).waitFor();
  await errors.waitFor({state:"visible"});
  assert(await page.locator('#features [data-feature="F3"].feature-error').getAttribute("title"));
  await record("12-suppressed");
  await command("suppress","13-restored");
  await row.getByText(name,{exact:true}).waitFor();
  await volume(22426.812073);
  await record("13-restored");
  await command("delete","14-deleted","");
  await row.waitFor({state:"detached"});
  await errors.waitFor({state:"visible"});
  await record("14-deleted");
  await page.locator("#undo").click();
  await volume(22426.812073);
  await record("15-history-undo");
  await page.locator("#redo").click();
  await row.waitFor({state:"detached"});
  await errors.waitFor({state:"visible"});
  await record("16-history-redo");
  return history;
 }
 async function activateTool(name){
  const control=page.locator(`[data-tool="${name}"]`);
  if(!(await control.isVisible()))await control.locator("xpath=ancestor::details[1]/summary").click();
  await control.click();
 }
 async function volume(expected){
  await page.waitForFunction(value=>Math.abs(Number(document.body.dataset.volume)-value)<.01
   && document.body.dataset.status==="Готово",expected);
 }
 async function revolveCases(){
  await documentMenu("new");await volume(0);await startSketch();
  await activateTool("rect");
  await page.mouse.click(...await pixel(10,-8));
  await page.mouse.click(...await pixel(20,8));
  for(const value of ["10","16"]){
   const before=await page.locator("#sk-info").getAttribute("data-revision");
   await offer.fill(value);await offer.press("Enter");await waitSketchRevision(before);
  }
  const profile=await pixel(15,0);
  await page.locator("#sk-finish").click();await cv.waitFor({state:"hidden"});
  const revolve={},dialog=page.locator("#solid-dialog"),error=page.locator("#preview-error");
  for(const [end,angle,back] of [["full",360,0],["one",90,0],["symmetric",120,0],["two",60,30]]){
   if(end==="full"){
    await page.locator("#revolve").click();await dialog.waitFor({state:"visible"});
    await page.mouse.click(...profile);
    await error.waitFor({state:"visible"});await capture("E-revolve-missing-axis");
    await page.locator("#solid-axis-std").selectOption("Y");
   }else await page.locator("#features [data-feature]").last().dblclick();
   await dialog.waitFor({state:"visible"});
   await page.locator("#solid-end").selectOption(end);
   if(end!=="full")await page.locator("#solid-value").fill(String(angle));
   if(back){
    await page.locator("#solid-angle2").fill("330");
    await error.waitFor({state:"visible"});await capture("E-revolve-invalid-two");
    await page.locator("#solid-angle2").fill(String(back));
   }
   const expected=(angle+back)*Math.PI/180*2400;
   await page.waitForFunction(v=>Math.abs(Number(document.body.dataset.previewVolume)-v)<.01,expected);
   const preview=Number(await page.locator("body").getAttribute("data-preview-volume"));
   await capture(`E-revolve-${end}-preview`);
   await page.locator("#solid-apply").click();await volume(expected);
   const features=JSON.parse(await saveDocument()).features;
   assert.equal(features.length,2);
   const saved=features.at(-1);
   assert.equal(saved.params.end,end);assert.deepEqual(saved.params.axis,{kind:"std",name:"Y"});
   await capture(`E-revolve-${end}-committed`);
   revolve[end]={volume_mm3:Number(await page.locator("body").getAttribute("data-volume")),preview_mm3:preview};
  }
  return revolve;
 }
 async function viewportPixel(x,y){
  return cv.evaluate((canvas,[x,y])=>{
   const rect=canvas.getBoundingClientRect();
   return [...canvas.getContext("2d").getImageData(Math.floor((x-rect.left)*canvas.width/rect.width),
    Math.floor((y-rect.top)*canvas.height/rect.height),1,1).data].slice(0,3);
  },await pixel(x,y));
 }
 async function cubeFaces(...directions){
  await page.waitForFunction(names=>{
   const visible=[...document.querySelectorAll("#view-cube [data-cube-face]:not([hidden])")].map(b=>b.dataset.cubeFace);
   return visible.sort().join()===names.sort().join();
  },directions);
 }
 async function clickCubeFacet(kind,components){
  const at=await page.locator(`#view-cube .cube-${kind}:visible`).first().evaluate(button=>{
   const points=[...button.style.clipPath.matchAll(/([\d.]+)px ([\d.]+)px/g)];
   const rect=button.getBoundingClientRect();
   return [rect.left,rect.top].map((start,i)=>start+points.reduce((sum,p)=>sum+Number(p[i+1]),0)/points.length);
  });
  await page.mouse.click(...at);
  await page.waitForFunction(want=>{
   const {position,target}=JSON.parse(document.body.dataset.camera);
   return position.filter((value,i)=>Math.abs(value-target[i])>.01).length===want;
  },components);
 }
 const offer=page.locator("#sk-offer-value");
 async function waitSketchRevision(before){
  await page.waitForFunction(r=>document.querySelector("#sk-info").getAttribute("data-revision")!==r
   && document.body.dataset.status==="Готово",before);
 }
 async function dimensionCases(){
  await documentMenu("new");await volume(0);await startSketch();
  for(const [tool,points] of [
   ["circle",[[-25,10],[-19,10]]],["arc",[[-2,8],[10,8],[4,14]]],
   ["line",[[-26,-18],[-12,-18]]],["line",[[5,-20],[16,-12]]]
  ]){
   await activateTool(tool);
   const before=await page.locator("#sk-info").getAttribute("data-revision");
   for(const point of points)await page.mouse.click(...await pixel(...point));
   await waitSketchRevision(before);
   if(await offer.isVisible())await offer.press("Escape");
  }
  for(const [kind,points,expression] of [
   ["diameter",[[-19,10],[-16,19]],"2 * 7"],["radius",[[8.24,12.24],[15,20]],"7"],
   ["angle",[[-20,-18],[11,-16],[0,-5]],"90 / 2"]
  ]){
   await activateTool("dimension");
   for(const point of points.slice(0,-1))await page.mouse.click(...await pixel(...point));
   const position=await pixel(...points.at(-1));
   await page.mouse.move(...position);
   await page.locator("#sk-dimension-preview").waitFor({state:"visible"});
   await capture(`C-${kind}-preview`);
   await page.mouse.click(...position);
   const editor=page.locator("#dimension-overlay input");
   await editor.fill(expression);
   await capture(`C-${kind}-editor`);
   const before=await page.locator("#sk-info").getAttribute("data-revision");
   await editor.press("Enter");await waitSketchRevision(before);
   await capture(`C-${kind}-result`);
  }
  await page.locator("#sk-finish").click();await cv.waitFor({state:"hidden"});
  const features=JSON.parse(await saveDocument()).features;
  const manual_dimensions={};
  for(const c of features.at(-1).params.sketch.constraints){
   if(["diameter","radius","angle"].includes(c.type))manual_dimensions[c.type]=c.value;
  }
  assert.deepEqual(manual_dimensions,{diameter:14,radius:7,angle:45});
  return manual_dimensions;
 }
 async function drawingCases(editOnly){
  const drawing={};
  for(const test of JSON.parse(await fs.readFile(new URL("./drawing.json",import.meta.url),"utf8"))){
   if(editOnly&&test.stage!=="D")continue;
   const name=test.tool,id=test.id||name,prefix=`${test.stage||"B"}-${id}`;
   await documentMenu("new");await volume(0);await startSketch();
   const setup=test.line?[{tool:"line",points:test.line}]:test.setup||[];
   for(const shape of setup){
    await activateTool(shape.tool);
    if(shape.construction)await page.locator("#construction").check();
    const before=await page.locator("#sk-info").getAttribute("data-revision");
    for(const point of shape.points)await page.mouse.click(...await pixel(...point));
    await waitSketchRevision(before);
    if(await offer.isVisible())await offer.press("Escape");
    if(shape.construction)await page.locator("#construction").uncheck();
   }
   if(test.select){
    await activateTool("select");
    for(const point of test.select)await page.mouse.click(...await pixel(...point));
   }
   await activateTool(name);await capture(`${prefix}-ready`);
   const revision=await page.locator("#sk-info").getAttribute("data-revision");
   const selection=[];
   async function selectionCount(){
    return Number((await page.locator("#sk-info").textContent()).match(/выбрано: (\d+)/)[1]);
   }
   for(const [index,[point,expected]] of (test.selection||[]).entries()){
    await page.mouse.click(...await pixel(...point));
    await capture(`${prefix}-selection-${index+1}`);
    selection.push(await selectionCount());
    assert.equal(selection.at(-1),expected,`${name} selection step ${index+1}`);
   }
   if(test.drag){
    await page.mouse.move(...await pixel(...test.drag[0]));await page.mouse.down();
    const before=await cv.getAttribute("data-drag-preview");
    await page.mouse.move(...await pixel(...test.drag[1]),{steps:4});
    await page.waitForFunction(r=>document.querySelector("#sketch-canvas").getAttribute("data-drag-preview")!==r,before);
    await capture(`${prefix}-drag-preview`);await page.mouse.up();
    await waitSketchRevision(revision);
    assert.equal(await selectionCount(),selection.at(-1));
   }
   for(const [index,point] of test.points.entries()){
    const step=String(index+1).padStart(2,"0"),position=await pixel(...point);
    await page.mouse.move(...position);await page.waitForTimeout(180);await capture(`${prefix}-${step}-move`);
    await page.mouse.click(...position);await page.waitForTimeout(180);await capture(`${prefix}-${step}-click`);
   }
   if(test.webParameter){
    await page.locator("#sk-op-value").fill(test.webParameter);await page.locator("#sk-op-value").press("Enter");
   }
   if(name==="polygon"||name==="polygon_out"){
    const sides=page.locator("#sk-sides");await sides.waitFor({state:"visible"});
    assert(await sides.evaluate(input=>input===document.activeElement));
    await capture(`${prefix}-parameters`);
    await sides.fill(test.qtParameter);await sides.press("Enter");
   }
   if(test.text){
    await page.locator("#sk-op-font").selectOption(test.font);
    await page.locator("#sk-op-text").fill(test.text);
    const stage=`${prefix}-parameters`;
    await page.locator("#sk-op-prompt").screenshot({path:path.join(output,stage+"-web.png")});actions.push(stage);
    await page.locator("#sk-op-apply").click();
   }
   for(const [key,value] of test.parameters||[]){
    const input=page.locator("#sk-op-"+key);
    await input.waitFor({state:"visible"});
    assert.equal(await page.locator("#sk-op-fields input:visible").count(),1,`${name} ${key}`);
    assert(await input.evaluate(el=>el===document.activeElement));
    await capture(`${prefix}-parameter-${key}`);
    await input.fill(value);
    await page.waitForFunction(()=>!document.querySelector("#sk-op-apply").disabled);
    await capture(`${prefix}-preview-${key}`);
    await input.press("Enter");
   }
   if(test.enter)await page.keyboard.press("Enter");
   if(test.escape)await page.keyboard.press("Escape");
   await waitSketchRevision(revision);
   if(await offer.isVisible()){await capture(`${prefix}-offer`);await offer.press("Escape");}
   await capture(`${prefix}-result`);
   await page.locator("#sk-finish").click();await cv.waitFor({state:"hidden"});
   const saved=JSON.parse(await saveDocument());
   const sketch=saved.features.find(feature=>feature.type==="sketch").params.sketch;
   const types=Object.values(sketch.entities).map(entity=>entity.type);
   assert(types.includes(test.type),`${name}: ${types}`);
   if(test.count)assert.equal(types.filter(type=>type===test.type).length,test.count,name);
   if(test.text)assert(Object.values(sketch.entities).some(entity=>entity.text===test.text));
   if(Object.hasOwn(test,"closed"))assert(Object.values(sketch.entities).some(entity=>entity.type==="spline"&&entity.closed===test.closed));
   drawing[id]={types,constraints:sketch.constraints.map(c=>c.type)};
   if(test.stage==="D")drawing[id].sketch=sketch;
   if(test.selection)drawing[id].selection=selection;
  }
  return drawing;
 }
 await page.goto(process.env.CAD_URL||"http://127.0.0.1:18086");
 await page.waitForFunction(()=>document.body.dataset.ready==="true",{},{timeout:240000});
 await capture("A-00-launch");
 await documentMenu("new");
 await page.waitForFunction(()=>document.body.dataset.status==="Готово");
 await capture("A-01-document");
 if(process.argv.includes("--dimensions-only")){
  const manual_dimensions=await dimensionCases();
  await fs.writeFile(path.join(output,"browser.json"),JSON.stringify({actions,manual_dimensions},null,2));
 }else if(process.argv.includes("--solids-only")){
  const revolve=await revolveCases();
  await fs.writeFile(path.join(output,"browser.json"),JSON.stringify({actions,revolve},null,2));
 }else if(process.argv.includes("--history-only")){
  const history=await historyCases();
  await fs.writeFile(path.join(output,"browser.json"),JSON.stringify({actions,history},null,2));
 }else if(process.argv.includes("--edit-only")){
  const drawing=await drawingCases(true);
  await fs.writeFile(path.join(output,"browser.json"),JSON.stringify({actions,drawing},null,2));
 }else await auditAll();

 async function auditAll(){
 await cubeFaces("front","right","top");
 assert.equal(await page.locator("#view-cube .cube-face").count(),6);
 assert.equal(await page.locator("#view-cube .cube-edge").count(),12);
 assert.equal(await page.locator("#view-cube .cube-corner").count(),8);
 await page.locator('#view-cube [data-cube-face="top"]').click();await cubeFaces("top");
 await capture("A-05-cube-top");
 const scene=await page.locator("#view > canvas").first().boundingBox();
 const pivot=[scene.x+.6*scene.width,scene.y+.5*scene.height];
 await page.mouse.move(...pivot);await page.mouse.down({button:"right"});
 await page.mouse.move(pivot[0]+160,pivot[1]-100,{steps:7});await page.mouse.up({button:"right"});
 await page.waitForFunction(()=>document.querySelectorAll("#view-cube [data-cube-face]:not([hidden])").length>1);
 await capture("A-06-cube-orbit");
 await documentMenu("view-iso");await cubeFaces("front","right","top");
 await clickCubeFacet("edge",2);await capture("A-07-cube-edge");
 await clickCubeFacet("corner",3);await capture("A-08-cube-corner");
 await documentMenu("view-iso");
 await startSketch();
 await cubeFaces("top");
 assert(await page.locator('#view-cube [data-cube-face="top"]').isDisabled());
 await capture("A-02-sketch");
 for(const [button,stage] of [["sk-finish","A-03-finish-empty"],["sk-cancel","A-04-cancel-sketch"]]){
  await page.locator("#"+button).click();await cv.waitFor({state:"hidden"});
  assert.equal(await page.locator("#features button").count(),0);
  assert(await page.locator("#undo").isDisabled());
  await capture(stage);await startSketch();
 }
 const viewport=JSON.parse(await cv.getAttribute("data-transform"));
 const background=await viewportPixel(25,28);
 assert(background.every(channel=>channel>=230),`Sketch background RGB ${background}`);
 const scaleBar=page.locator("#scale-bar");
 assert.equal(await scaleBar.locator("b").textContent(),"10 мм");
 assert(Math.abs((await scaleBar.locator("span").boundingBox()).width-10*viewport.scale)<1);
 await page.locator('[data-tool="rect"]').click();
 await capture("B-01-rectangle-ready");
 await page.mouse.click(...await pixel(-16,-10));
 await page.mouse.move(...await pixel(14,10));
 const preview=await viewportPixel(0,10);
 assert(preview[2]>200&&preview[0]<100,`Rectangle preview RGB ${preview}`);
 await capture("B-02-rectangle-preview");
 await page.mouse.click(...await pixel(14,10));
 await offer.waitFor({state:"visible"});
 async function checkOffer(x,y,dx,dy){
  const point=await pixel(x,y),box=await offer.boundingBox();
  assert(Math.abs(box.x+box.width/2-point[0]-dx)<2,`Inline field x (${box.x}, ${point[0]})`);
  assert(Math.abs(box.y+box.height/2-point[1]-dy)<2,`Inline field y (${box.y}, ${point[1]})`);
  assert(await offer.evaluate(input=>input===document.activeElement && input.selectionEnd-input.selectionStart===input.value.length));
 }
 await checkOffer(-1,10,0,-14);
 await capture("B-03-rectangle-width");
 const dims=[];
 for(const [value,stage] of [["30","B-04-rectangle-height"],["20","B-05-rectangle-dimensioned"]]){
  await offer.fill(value);await offer.press("Enter");
  await page.waitForFunction(n=>document.querySelectorAll('#sk-constraints [data-constraint-type="distance"]').length===n
   && document.body.dataset.status==="Готово",dims.length+1);
  if(!dims.length)await checkOffer(14,0,28,0);
  await capture(stage);
  dims.push(Number(value));
 }
 const constraints=await page.locator("#sk-constraints [data-constraint-type]").evaluateAll(rows=>rows.map(r=>r.dataset.constraintType));
 const badges=page.locator("#constraint-overlay .constraint-badge");
 assert.equal(await badges.count(),4);
 assert.equal(await page.locator("#dimension-overlay .dimension-label").count(),2);
 await activateTool("select");
 await capture("C-01-constraints");
 const label=page.locator("#dimension-overlay").getByRole("button",{name:"30",exact:true});
 const labelBefore=await label.boundingBox();
 const [lx,ly]=[labelBefore.x+labelBefore.width/2,labelBefore.y+labelBefore.height/2];
 await page.mouse.move(lx,ly);await page.mouse.down();await page.mouse.move(lx+20,ly-25,{steps:4});await page.mouse.up();
 await page.waitForFunction(x=>Math.abs([...document.querySelectorAll(".dimension-label")].find(n=>n.textContent==="30").getBoundingClientRect().x-x)>15,labelBefore.x);
 await capture("C-02-dimension-moved");
 await page.locator("#sk-undo").click();
 await page.waitForFunction(x=>Math.abs([...document.querySelectorAll(".dimension-label")].find(n=>n.textContent==="30").getBoundingClientRect().x-x)<1,labelBefore.x);
 await capture("C-03-dimension-undo");
 await badges.first().click();
 assert.equal(await badges.first().getAttribute("aria-pressed"),"true");
 await page.keyboard.press("Delete");await badges.nth(3).waitFor({state:"detached"});
 await capture("C-04-constraint-removed");
 await page.locator("#sk-undo").click();await badges.nth(3).waitFor({state:"visible"});
 await capture("C-05-constraint-restored");
 await page.locator("#sk-finish").click();await cv.waitFor({state:"hidden"});
 await page.waitForFunction(scale=>{
  const {position,target}=JSON.parse(document.body.dataset.camera);
  const ruler=document.querySelector("#scale-bar span").getBoundingClientRect();
  return Math.hypot(position[0]-target[0],position[1]-target[1])<.001
   && position[2]>target[2]&&Math.abs(ruler.width-10*scale)<1;
 },viewport.scale);
 const sketchCamera=JSON.parse(await page.locator("body").getAttribute("data-camera"));
 function viewDirection({position,target}){
  const offset=position.map((n,i)=>n-target[i]),length=Math.hypot(...offset);
  return offset.map(n=>n/length);
 }
 async function sameSketchFraming(){
  const camera=JSON.parse(await page.locator("body").getAttribute("data-camera"));
  const expected=viewDirection(sketchCamera);
  assert.deepEqual(camera.target,sketchCamera.target);
  assert(viewDirection(camera).every((n,i)=>Math.abs(n-expected[i])<1e-6));
  assert(Math.abs((await scaleBar.locator("span").boundingBox()).width-10*viewport.scale)<1);
 }
 await capture("F-01-sketch-committed");
 await page.locator("#extrude").click();
 const solidDialog=page.locator("#solid-dialog");await solidDialog.waitFor({state:"visible"});
 assert.equal((await solidDialog.boundingBox()).width,300);
 assert.equal(await page.locator("#solid-regions input:checked").count(),0);
 assert.equal(await page.locator("body").getAttribute("data-preview-volume"),null);
 await capture("E-01-extrude-dialog");
 const model=await page.locator("#view > canvas").first().boundingBox();
 await page.mouse.click(model.x+model.width/2-44,model.y+model.height/2+38);
 const area=Number(await page.locator("#solid-regions input:checked").getAttribute("data-area"));
 await page.locator("#solid-value").fill("10");
 await page.waitForFunction(()=>Math.abs(Number(document.body.dataset.previewVolume)-6000)<.01);
 await capture("E-02-extrude-preview");
 await sameSketchFraming();
 await page.locator("#solid-apply").click();await volume(6000);
 await capture("E-03-extrude-committed");
 await sameSketchFraming();
 for(const [control,expected,stage] of [["undo",0,"F-02-undo"],["redo",6000,"F-03-redo"]]){
  await page.locator("#"+control).click();await volume(expected);await capture(stage);
 }
 await page.locator("#features [data-feature]").first().dblclick();
 await cv.waitFor({state:"visible"});
 await label.dblclick();
 const editDimension=page.locator("#dimension-overlay input");
 await editDimension.fill("36");
 await capture("F-04-early-sketch-dimension");
 const beforeEdit=await page.locator("#sk-info").getAttribute("data-revision");
 await editDimension.press("Enter");
 await waitSketchRevision(beforeEdit);
 await page.locator("#sk-finish").click();await volume(7200);
 const rebuilt=Number(await page.locator("body").getAttribute("data-volume"));
 await capture("F-05-early-sketch-rebuilt");
 assert(Math.abs(area-600)<1e-4);
 const drawing=await drawingCases(false);
 const projects={};
 if(process.env.CAD_EXAMPLES){
  const settings={bracket:{before:22426.812073,edited:23621.542165,operations:[["F3","fillet"],["F8","chamfer"],["F2","extrude",42,24948]]},
   hinge_parts:{before:28229.261008,edited:27990.342887,operations:[["F6","extrude",25,27990.342887]]}};
  for(const [name,{before,edited,operations}] of Object.entries(settings)){
   await openDocument(path.join(process.env.CAD_EXAMPLES,name+".fshape"));
   await volume(before);await capture(`G-${name}-opened`);
   for(const [id,tool,depth,previewVolume] of operations){
    await page.locator(`[data-feature="${id}"]`).dblclick();
    await page.locator("#solid-dialog").waitFor({state:"visible"});
    await page.waitForFunction(()=>document.body.dataset.previewVolume!==undefined);
    await capture(`G-${name}-${tool}-edit`);
    if(depth){
     await page.locator("#solid-value").fill(String(depth));
     await page.waitForFunction(v=>Math.abs(Number(document.body.dataset.previewVolume)-v)<.01,previewVolume);
     await page.locator("#solid-apply").click();await volume(edited);
    }else await page.locator("#solid-cancel").click();
   }
   const saved=await saveDocument(),after=Number(await page.locator("body").getAttribute("data-volume"));
   const qtFile=path.join(output,`${name}-qt.fshape`);
   await fs.writeFile(path.join(output,`${name}-web.fshape`),saved);
   await capture(`G-${name}-saved`);
   await openDocument(qtFile);await volume(after);
   const reexported=JSON.parse(await saveDocument()),fromQt=JSON.parse(await fs.readFile(qtFile));
   assert.deepEqual(reexported.features,fromQt.features);
   await capture(`G-${name}-from-qt`);
   projects[name]={before_mm3:before,after_mm3:after,parts:Number(await page.locator("body").getAttribute("data-meshes"))};
  }
 }
 const history=process.env.CAD_EXAMPLES?await historyCases():{};
 const revolve=await revolveCases();
 const manual_dimensions=await dimensionCases();
 await fs.writeFile(path.join(output,"browser.json"),JSON.stringify({actions,viewport,dimensions_mm:dims,area_mm2:area,
  volume_mm3:6000,rebuilt_mm3:rebuilt,constraints,background,preview,drawing,projects,history,revolve,manual_dimensions},null,2));
 }
}finally{
 await browser.close();
}
