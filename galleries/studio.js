const el = id => document.getElementById(id);
let draft;
let uploaded = 0;
function reset() {draft=null; uploaded=0; el('result').hidden=true;}
el('files').onchange = reset;
el('name').oninput = reset;
async function post(path,body,type) {
  const response = await fetch('/galleries/api/'+path,{method:'POST',headers:{Authorization:'Bearer '+el('key').value,'Content-Type':type},body});
  const data = await response.json();
  if (!response.ok) throw Error(data.error || 'Delivery failed.');
  return data;
}
el('studio').onsubmit = async event => {
  event.preventDefault();
  const files = Array.from(el('files').files);
  if (files.length>300 || files.some(f=>!f.size || f.size>64*1024*1024)) {
    el('status').textContent='Choose up to 300 nonempty images, each under 64 MB.'; return;
  }
  const controls = Array.from(el('studio').elements);
  controls.forEach(control=>control.disabled=true);
  try {
    if (!draft) draft = await post('new',JSON.stringify({title:el('name').value,total:files.length}),'application/json');
    for (;uploaded<files.length;uploaded++) {
      const file = files[uploaded];
      el('status').textContent='Uploading '+(uploaded+1)+' of '+files.length+'…';
      await post(draft.id+'/upload/'+uploaded+'?name='+encodeURIComponent(file.name),file,'application/octet-stream');
    }
    el('status').textContent='Preparing the full-resolution ZIP…';
    await post(draft.id+'/publish',null,'application/json');
    const url = new URL('/galleries/',location.origin);
    url.hash=draft.id+'.'+draft.token;
    el('link').value=url.href;
    el('visit').href=url.href;
    el('result').hidden=false;
    el('status').textContent='Gallery ready. Anyone with this private link can download the photos.';
  } catch(error) {
    el('status').textContent=(error.message || 'Upload interrupted.')+' You can retry on this page.';
  } finally {controls.forEach(control=>control.disabled=false);}
};
el('copy').onclick = async () => {
  try {await navigator.clipboard.writeText(el('link').value); el('status').textContent='Private link copied.';}
  catch {el('link').select(); el('status').textContent='Select and copy the private link.';}
};
