let py;
const send = stage => postMessage({stage});
const local = new URL("./", self.location.href);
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
  const families=await manifest.json(),fontDirectory="/cad/fonts";
  py.FS.mkdirTree(fontDirectory);
  py.FS.writeFile(fontDirectory+"/index.json",JSON.stringify(families));
  await Promise.all(Object.values(families).flat().map(async name=>{
    const file=await fetch(new URL("fonts/"+name,local));
    if(!file.ok)throw Error("Missing CAD font: "+name);
    py.FS.writeFile(fontDirectory+"/"+name,new Uint8Array(await file.arrayBuffer()));
  }));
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
      py.globals.set("request_json", JSON.stringify(payload));
      const reply=JSON.parse(py.runPython("dispatch(request_json)"));
      if(reply.error){console.error(reply.detail);postMessage({requestId,error:reply.error});}
      else postMessage({requestId,result:reply.result});
    } catch (err) {
      console.error(err);
      postMessage({requestId, error: payload.op==="init"?"Не удалось загрузить ядро FreeShape":"Ошибка вычисления"});
    }
  });
};
