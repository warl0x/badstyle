const byId = id => document.getElementById(id);
const match = location.hash.slice(1).match(/^([0-9a-f]{24})\.([A-Za-z0-9_-]{43})$/);
const dialog = byId('viewer');
let photos = [];
let index = 0;
let api = '';
function show(position) {
  index = (position + photos.length) % photos.length;
  const photo = photos[index];
  byId('full').src = api + 'photo/' + photo.slot;
  byId('full').alt = photo.name;
  byId('download').href = byId('full').src + '?download';
  byId('counter').textContent = (index + 1) + ' / ' + photos.length;
  if (!dialog.open) dialog.showModal();
}
async function load() {
  if (!match) return;
  api = '/galleries/api/' + match[1] + '/';
  byId('status').textContent = 'Opening your gallery…';
  const auth = await fetch(api+'open', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:match[2]})});
  if (!auth.ok) throw Error();
  const result = await fetch(api+'info');
  if (!result.ok) throw Error();
  const data = await result.json();
  photos = data.photos;
  byId('title').textContent = data.title;
  byId('status').textContent = photos.length + (photos.length === 1 ? ' photograph' : ' photographs');
  byId('archive').href = api+'zip';
  byId('archive').hidden = false;
  for (const [i,photo] of photos.entries()) {
    const button = document.createElement('button');
    const image = document.createElement('img');
    image.loading = 'lazy';
    image.src = api+'thumb/'+photo.slot;
    image.alt = 'View '+photo.name;
    button.append(image);
    button.onclick = () => show(i);
    byId('grid').append(button);
  }
}
byId('close').onclick = () => dialog.close();
byId('prev').onclick = () => show(index-1);
byId('next').onclick = () => show(index+1);
dialog.addEventListener('keydown', event => {
  if (event.key === 'ArrowLeft') show(index-1);
  if (event.key === 'ArrowRight') show(index+1);
});
let touch;
byId('full').ontouchstart = event => {touch=event.changedTouches[0].clientX;};
byId('full').ontouchend = event => {
  const delta = event.changedTouches[0].clientX-touch;
  if (Math.abs(delta)>55) show(index + (delta<0 ? 1 : -1));
};
window.addEventListener('hashchange',()=>location.reload());
load().catch(()=>{byId('status').textContent='This gallery could not be opened. Try the complete private link from your photographer.';});
