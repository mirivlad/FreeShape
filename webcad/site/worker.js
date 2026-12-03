let py;
const send = stage => postMessage({stage});
const local = new URL("./", self.location.href);
const fontDirectory="/cad/fonts";
let bundledFonts;
const localFonts=[];
async function fontStorage(mode, action) {
  const db=await new Promise((resolve,reject)=>{
    const request=indexedDB.open("freeshape-fonts",1);
    request.onupgradeneeded=()=>request.result.createObjectStore("faces",{keyPath:["family","style"]});
    request.onsuccess=()=>resolve(request.result);
    request.onerror=()=>reject(request.error);
  });
  try {
    return await new Promise((resolve,reject)=>{
      const transaction=db.transaction("faces",mode);
      const request=action(transaction.objectStore("faces"));
      transaction.oncomplete=()=>resolve(request.result);
      transaction.onabort=()=>reject(transaction.error);
    });
  } finally {db.close();}
}
function writeFontCatalog() {
  const imported=new Map();
  for(const {family,style,path} of localFonts){
    if(!imported.has(family))imported.set(family,Array(4).fill(null));
    imported.get(family)[style]=path;
  }
  py.FS.writeFile(fontDirectory+"/index.json",JSON.stringify({...bundledFonts,...Object.fromEntries(imported)}));
}
async function installFont(font) {
  if(!(font instanceof ArrayBuffer)||font.byteLength>100*1024*1024)throw Error("Некорректный файл шрифта");
  await py.loadPackage("fonttools");
  const path="local-"+localFonts.length+".ttf",fullPath=fontDirectory+"/"+path;
  py.FS.writeFile(fullPath,new Uint8Array(font));
  let record;
  try {
    py.globals.set("local_font_path",fullPath);
    const details=JSON.parse(py.runPython("json.dumps(web_font_details(local_font_path))"));
    if(details.error)throw Error(details.error);
    const {family,style}=details;
    if(Object.hasOwn(bundledFonts,family)||localFonts.some(f=>f.family===family&&f.style===style)){
      throw Error("Шрифт «"+family+"» с этим начертанием уже установлен");
    }
    record={family,style,font};
    await fontStorage("readwrite",store=>store.add(record));
  } catch(err) {
    py.FS.unlink(fullPath);throw err;
  }
  localFonts.push({family:record.family,style:record.style,path});
  writeFontCatalog();
  return record.family;
}

async function boot() {
  send("Loading Python / WebAssembly");
  importScripts(new URL("runtime/pyodide.js", local).href);
  const config = await (await fetch(new URL("runtime.json", local))).json();
  py = await loadPyodide({indexURL: new URL("runtime/", local).href});
  send("Loading NumPy and OCP.wasm");
  await py.loadPackage(["numpy", "micropip"]);
  py.globals.set("wheel_url", new URL("runtime/" + config.wheel, local).href);
  await py.runPythonAsync("import micropip\nawait micropip.install(wheel_url, deps=False)");
  send("Importing original FreeShape modules");
  const zip = await fetch(new URL("freeshape.zip", local));
  if (!zip.ok) throw Error("Missing FreeShape sources");
  py.unpackArchive(await zip.arrayBuffer(), "zip", {extractDir: "/cad"});
  const response = await fetch(new URL("bridge.py", local));
  if (!response.ok) throw Error("Missing Python bridge");
  const manifest=await fetch(new URL("fonts/index.json",local));
  if(!manifest.ok)throw Error("Missing CAD font catalogue");
  bundledFonts=await manifest.json();
  py.FS.mkdirTree(fontDirectory);
  await Promise.all(Object.values(bundledFonts).flat().map(async name=>{
    const file=await fetch(new URL("fonts/"+name,local));
    if(!file.ok)throw Error("Missing CAD font: "+name);
    py.FS.writeFile(fontDirectory+"/"+name,new Uint8Array(await file.arrayBuffer()));
  }));
  try {
    for(const {family,style,font} of await fontStorage("readonly",store=>store.getAll())){
      const path="local-"+localFonts.length+".ttf";
      py.FS.writeFile(fontDirectory+"/"+path,new Uint8Array(font));
      localFonts.push({family,style,path});
    }
  } catch(err) {
    console.warn("Local CAD fonts unavailable",err);
  }
  writeFontCatalog();
  py.globals.set("web_font_directory",fontDirectory);
  py.runPython("import sys, os\nsys.path.insert(0, '/cad')\nos.environ['FREESHAPE_NO_PLUGINS']='1'\nos.environ['FREESHAPE_WEB_FONT_DIR']=web_font_directory");
  py.runPython(await response.text());
  return JSON.parse(py.runPython("runtime_info()"));
}
let queue = Promise.resolve();
onmessage = ({data}) => {
  const {requestId,payload}=data;
  queue = queue.then(async () => {
    try {
      if (payload.op === "init") {
        postMessage({requestId, result: await boot()});
        return;
      }
      let installedFont;
      if(payload.op==="install_font"){
        try{
          installedFont=await installFont(payload.font);
        }catch(err){
          console.error(err);
          const message=err.name==="PythonError"?"Не удалось прочитать шрифт":err.message;
          postMessage({requestId,error:message||"Не удалось сохранить шрифт в браузере"});
          return;
        }
      }
      py.globals.set("request_json",JSON.stringify(installedFont?{op:"rebuild",font_catalog_changed:true}:payload));
      const reply=JSON.parse(py.runPython("dispatch(request_json)"));
      if(reply.error){console.error(reply.detail);postMessage({requestId,error:reply.error});}
      else{
        if(installedFont)reply.result.installed_font=installedFont;
        postMessage({requestId,result:reply.result});
      }
    } catch (err) {
      console.error(err);
      postMessage({requestId, error: payload.op==="init"?"Не удалось загрузить ядро FreeShape":"Ошибка вычисления"});
    }
  });
};
