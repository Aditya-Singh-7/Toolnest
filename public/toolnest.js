
const $=(s,r=document)=>r.querySelector(s),app=$('#app');
const T=[
{id:'merge-pdf',c:'pdf',i:'🗂️',n:'Merge PDF',d:'Combine several PDFs into one file.'},
{id:'split-pdf',c:'pdf',i:'✂️',n:'Split PDF',d:'Extract pages or ranges into new PDFs.'},
{id:'compress-pdf',c:'pdf',i:'🗜️',n:'Compress PDF',d:'Shrink PDFs and see the real size change.'},
{id:'jpg-to-pdf',c:'pdf',i:'🖼️',n:'JPG to PDF',d:'Turn images into one PDF with size and margin options.'},
{id:'extract-pdf-pages',c:'pdf',i:'📤',n:'Extract PDF Pages',d:'Create a new PDF from selected pages.'},
{id:'delete-pdf-pages',c:'pdf',i:'🗑️',n:'Delete PDF Pages',d:'Remove unwanted pages from a PDF.'},
{id:'rotate-pdf',c:'pdf',i:'🔄',n:'Rotate PDF',d:'Rotate all or selected pages by 90, 180 or 270 degrees.'},
{id:'add-page-numbers',c:'pdf',i:'🔢',n:'Add Page Numbers',d:'Number PDF pages with position and format options.'},
{id:'pdf-watermark',c:'pdf',i:'💧',n:'PDF Watermark',d:'Stamp text across PDF pages with opacity and rotation.'},
{id:'image-converter',c:'image',i:'🔁',n:'Image Converter',d:'Convert between JPG, PNG and WebP.'},
{id:'image-compressor',c:'image',i:'📉',n:'Image Compressor',d:'Reduce image size with a quality slider.'},
{id:'image-resizer',c:'image',i:'📐',n:'Image Resizer',d:'Change width and height, keep proportions.'},
{id:'image-color-picker',c:'image',i:'🎨',n:'Image Color Picker',d:'Click an image to get HEX, RGB and HSL.'},
{id:'image-to-base64',c:'image',i:'🧬',n:'Image to Base64',d:'Convert an image into a Base64 string.'},
{id:'base64-to-image',c:'image',i:'🖼️',n:'Base64 to Image',d:'Decode Base64 into a viewable, downloadable image.'},
{id:'word-counter',c:'text',i:'🔤',n:'Word Counter',d:'Words, characters, sentences, reading time.'},
{id:'character-counter',c:'text',i:'🔡',n:'Character Counter',d:'Live character, word and sentence counts.'},
{id:'case-converter',c:'text',i:'Aa',n:'Case Converter',d:'Upper, lower, title, sentence and alternating case.'},
{id:'remove-duplicate-lines',c:'text',i:'🧹',n:'Remove Duplicate Lines',d:'Delete repeated lines, keep the original order.'},
{id:'remove-extra-spaces',c:'text',i:'␣',n:'Remove Extra Spaces',d:'Clean up extra spaces and blank lines.'},
{id:'text-diff-checker',c:'text',i:'🔍',n:'Text Diff Checker',d:'Compare two texts and highlight changes.'},
{id:'json-formatter',c:'dev',i:'{ }',n:'JSON Formatter',d:'Format, validate and minify JSON.'},
{id:'json-minifier',c:'dev',i:'📦',n:'JSON Minifier',d:'Strip spaces and line breaks from JSON.'},
{id:'url-encoder-decoder',c:'dev',i:'🔗',n:'URL Encoder/Decoder',d:'Encode and decode URLs and components.'},
{id:'base64-encoder-decoder',c:'dev',i:'🔐',n:'Base64 Encoder/Decoder',d:'Convert text to and from Base64.'},
{id:'html-formatter',c:'dev',i:'🌐',n:'HTML Formatter',d:'Indent and tidy HTML code.'},
{id:'css-formatter',c:'dev',i:'🎀',n:'CSS Formatter',d:'Format CSS with consistent indentation.'},
{id:'javascript-formatter',c:'dev',i:'⚙️',n:'JavaScript Formatter',d:'Beautify JavaScript code.'},
{id:'uuid-generator',c:'dev',i:'🆔',n:'UUID Generator',d:'Generate one or many random UUIDs.'},
{id:'password-generator',c:'prod',i:'🔑',n:'Password Generator',d:'Create strong random passwords securely.'},
{id:'percentage-calculator',c:'calc',i:'％',n:'Percentage Calculator',d:'Percent of, change and difference.'},
{id:'age-calculator',c:'calc',i:'🎂',n:'Age Calculator',d:'Age in years, months and days.'},
{id:'date-difference-calculator',c:'calc',i:'📅',n:'Date Difference',d:'Time between two dates.'},
{id:'image-to-text',c:'image',i:'',n:'Image to Text (OCR)',d:'Extract text from images, right in your browser.'},
{id:'social-media-image-resizer',c:'image',i:'',n:'Social Media Image Resizer',d:'Resize images for Instagram, Facebook, YouTube and LinkedIn.'},
{id:'image-watermark',c:'image',i:'',n:'Image Watermark',d:'Add a text or logo watermark to your images.'},
{id:'regex-tester',c:'dev',i:'',n:'Regex Tester',d:'Test regular expressions with live match highlighting.'},
{id:'xml-formatter',c:'dev',i:'',n:'XML Formatter and Validator',d:'Format, minify and validate XML with clear errors.'},
{id:'sql-formatter',c:'dev',i:'',n:'SQL Formatter',d:'Format and minify SQL for easier reading.'}];
const CAT={pdf:'PDF Tools',image:'Image Tools',text:'Text Tools',dev:'Developer Tools',prod:'Productivity',calc:'Calculators'};
const CS={pdf:'pdf-tools',image:'image-tools',text:'text-tools',dev:'developer-tools',prod:'productivity-tools',calc:'calculator-tools'};
const CD={pdf:'Merge, split, compress and tidy up your PDFs in a few clicks. Each tool page shows where your files are processed.',image:'Convert, shrink and resize images, pick colors and work with Base64, all without installing anything.',text:'Count, clean, convert and compare text quickly, then copy the result wherever you need it.',dev:'Format and convert JSON, HTML, CSS, JavaScript, URLs and Base64 with clear, readable results.',prod:'Small helpers that make everyday tasks easier, like creating strong passwords.',calc:'Quick answers for percentages, ages and date differences, shown in simple result cards.'};
const MAX=50*1024*1024;
const sz=b=>b<1024?b+' B':b<1048576?(b/1024).toFixed(1)+' KB':(b/1048576).toFixed(2)+' MB';
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let tt;function toast(m){const t=$('#toast');t.textContent=m;t.classList.add('s');clearTimeout(tt);tt=setTimeout(()=>t.classList.remove('s'),2400)}
let urls=[];function mk(blob,name){const u=URL.createObjectURL(blob);urls.push(u);return `<a class="btn pri" href="${u}" download="${esc(name)}">Download ${esc(name)} (${sz(blob.size)})</a>`}
function cleanup(){urls.forEach(URL.revokeObjectURL);urls=[]}
const card=t=>`<a class="card" data-c="${t.c}" href="/${t.id}/"><div class="ic">${ic(t)}</div><small class="cl">${CAT[t.c]}</small><h3>${t.n}</h3><p>${t.d}</p><span class="go">Open tool →</span></a>`;
function initCars(root){root.querySelectorAll('.car').forEach(c=>{if(c.classList.contains('ready'))return;c.classList.add('ready');const ct=$('.ct',c),pv=$('.prev',c),nx=$('.next',c);
 const upd=()=>{const mx=ct.scrollWidth-ct.clientWidth;c.classList.toggle('noov',mx<=2);pv.disabled=ct.scrollLeft<=2;nx.disabled=ct.scrollLeft>=mx-2};
 const step=d=>{const f=ct.firstElementChild;if(!f)return;const w=f.offsetWidth+14,n=Math.max(1,Math.floor((ct.clientWidth+14)/w));ct.scrollBy({left:d*n*w,behavior:'smooth'})};
 pv.onclick=()=>step(-1);nx.onclick=()=>step(1);ct.addEventListener('scroll',upd,{passive:true});window.addEventListener('resize',upd);setTimeout(upd,0);setTimeout(upd,400)})}
function theme(){const r=document.documentElement,n=r.dataset.theme==='light'?'dark':'light';r.classList.add('tt');r.dataset.theme=n;try{localStorage.setItem('tn-theme',n)}catch(e){}setTimeout(()=>r.classList.remove('tt'),450)}
$('#th').onclick=theme;

/* Highlights the current section in the main nav (the markup itself is server-rendered). */
function markNav(){const p=location.pathname,t=T.find(x=>p==='/'+x.id+'/'),cat=t?CS[t.c]:Object.values(CS).find(v=>p==='/'+v+'/'),target=p==='/tools/'?'/tools/':cat?'/'+cat+'/':null;
 document.querySelectorAll('.links a').forEach(a=>{if(target&&new URL(a.href).pathname===target)a.setAttribute('aria-current',p===target?'page':'true');else a.removeAttribute('aria-current')})}
/* Homepage sentence picker: "I want to [merge] [PDF files]" -> Let's go */
function pickInit(){const s=$('#task');if(!s)return;const t=$('#vbt'),o=$('#ob'),g=$('#gotask'),pk=$('.pick');
 const upd=()=>{const x=s.selectedOptions[0];t.textContent=x.dataset.v;o.textContent=x.dataset.o;g.href='/'+s.value+'/';pk.dataset.c=x.dataset.c};
 s.addEventListener('change',upd);upd()}
function home(){const fa=l=>l.map(card).join('');
 rotHero();pickInit();initCars(app);fillIcons(app);const rest=$('#home-rest'),res=$('#res');
 const show=v=>{v=v.trim().toLowerCase();if(!v){res.innerHTML='';rest.hidden=false;return}const l=T.filter(t=>(t.n+' '+t.d+' '+CAT[t.c]).toLowerCase().includes(v));rest.hidden=true;res.innerHTML=l.length?`<h2>${l.length} result${l.length>1?'s':''}</h2><div class="grid">${fa(l)}</div>`:'<p class="note">No tool matches that. Try "pdf", "image" or "json".</p>';fillIcons(res)};
 $('#q').oninput=e=>show(e.target.value);$('#q').onkeydown=e=>{if(e.key==='Enter'){const a=res.querySelector('a');if(a)location.href=a.getAttribute('href')}}}

const IC={scan:'<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M7 8h8M7 12h10M7 16h6"/>',share:'<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.6 13.5 6.8 4M15.4 6.5l-6.8 4"/>',regex:'<path d="M17 3v10M12.67 5.5l8.66 5M12.67 10.5l8.66-5M9 17a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1v3a1 1 0 0 0 1 1h4a1 1 0 0 0 1-1z"/>',db:'<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5M3 12a9 3 0 0 0 18 0"/>',file:'<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h5"/>',image:'<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/>',type:'<path d="M4 7V4h16v3M9 20h6M12 4v16"/>',code:'<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>',key:'<circle cx="7.5" cy="15.5" r="4.5"/><path d="m21 2-9.6 9.6M15.5 7.5l3 3"/>',layers:'<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5M2 12l10 5 10-5"/>',scissors:'<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12"/>',shrink:'<path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/>',refresh:'<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',resize:'<path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/>',hash:'<path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/>',trash:'<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',drop:'<path d="M12 22a7 7 0 0 0 7-7c0-2-1-3.9-3-5.5s-3.5-4-4-6.5c-.5 2.5-2 4.9-4 6.5C6 11.1 5 13 5 15a7 7 0 0 0 7 7z"/>',pipette:'<path d="m2 22 1-1h3l9-9M3 21v-3l9-9"/><path d="m15 6 3.4-3.4a2.1 2.1 0 1 1 3 3L18 9l.4.4a2.1 2.1 0 1 1-3 3l-3.8-3.8a2.1 2.1 0 1 1 3-3z"/>',link:'<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',braces:'<path d="M8 3H7a2 2 0 0 0-2 2v5a2 2 0 0 1-2 2 2 2 0 0 1 2 2v5a2 2 0 0 0 2 2h1M16 21h1a2 2 0 0 0 2-2v-5a2 2 0 0 1 2-2 2 2 0 0 1-2-2V5a2 2 0 0 0-2-2h-1"/>',cal:'<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',percent:'<path d="M19 5 5 19"/><circle cx="6.5" cy="6.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/>',diff:'<path d="M12 3v18M5 8h4M5 16h4M15 8h4"/>',copy:'<rect x="8" y="8" width="14" height="14" rx="2"/><path d="M4 16a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2"/>',space:'<path d="M4 8v8h16V8"/>',globe:'<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15 15 0 0 1 0 20 15 15 0 0 1 0-20"/>',calc:'<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M8 6h8M8 10h.01M12 10h.01M16 10h.01M8 14h.01M12 14h.01M16 14h.01M8 18h8"/>'};
const ICM={'image-to-text':'scan','social-media-image-resizer':'share','image-watermark':'drop','regex-tester':'regex','xml-formatter':'code','sql-formatter':'db','merge-pdf':'layers','split-pdf':'scissors','compress-pdf':'shrink','extract-pdf-pages':'file','delete-pdf-pages':'trash','rotate-pdf':'refresh','add-page-numbers':'hash','pdf-watermark':'drop','jpg-to-pdf':'image','image-converter':'refresh','image-compressor':'shrink','image-resizer':'resize','image-color-picker':'pipette','image-to-base64':'code','base64-to-image':'image','word-counter':'type','character-counter':'type','case-converter':'type','remove-duplicate-lines':'copy','remove-extra-spaces':'space','text-diff-checker':'diff','json-formatter':'braces','json-minifier':'braces','url-encoder-decoder':'link','base64-encoder-decoder':'code','html-formatter':'globe','css-formatter':'code','javascript-formatter':'code','uuid-generator':'hash','password-generator':'key','percentage-calculator':'percent','age-calculator':'cal','date-difference-calculator':'cal'};
const ic=t=>`<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${IC[ICM[t.id]||'file']}</svg>`;
const dc=(x,y,l,k=1)=>`<g transform="translate(${x},${y}) scale(${k})"><path d="M0 4a4 4 0 0 1 4-4h26l14 14v52a4 4 0 0 1-4 4H4a4 4 0 0 1-4-4z" fill="var(--card)" stroke="var(--bd)" stroke-width="2"/><path d="M30 0v14h14" fill="var(--pr2)" stroke="var(--bd)" stroke-width="2"/><rect x="5" y="40" width="34" height="15" rx="4" fill="var(--pr)"/><text x="22" y="51" text-anchor="middle" font-size="9" font-weight="700" fill="#fff" font-family="sans-serif">${l}</text></g>`;
const ar=(x,y)=>`<path class="ar" d="M${x} ${y}h34m-9-9 9 9-9 9" stroke="var(--pr)" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>`;
const bars=(x,y,ws,c='var(--bd)')=>ws.map((w,i)=>`<rect x="${x}" y="${y+i*16}" width="${w}" height="8" rx="4" fill="${c}"/>`).join('');
const pnl=(x,l,b)=>`<rect x="${x}" y="22" width="130" height="106" rx="14" fill="var(--card)" stroke="var(--bd)" stroke-width="2"/><text x="${x+14}" y="46" font-size="12" font-weight="700" fill="var(--pr)" font-family="sans-serif">${l}</text>${b}`;
const AK={
 merge:l=>dc(24,18,l[0])+dc(38,34,l[0])+dc(52,50,l[0])+ar(135,75)+dc(220,20,l[0],1.5),
 split:l=>dc(30,20,l[0],1.5)+ar(130,75)+dc(210,14,l[0],.8)+dc(250,40,l[0],.8)+dc(290,66,l[0],.8),
 shrink:l=>dc(40,14,l[0],1.6)+ar(140,75)+dc(240,52,l[0],.9)+`<text x="70" y="140" text-anchor="middle" font-size="12" fill="var(--mu)" font-family="sans-serif">Larger</text><text x="262" y="140" text-anchor="middle" font-size="12" fill="var(--ok)" font-weight="700" font-family="sans-serif">Smaller</text>`,
 fmt:l=>{const n=l.length,xs=n===2?[60,250]:[20,150,280];return l.map((s,i)=>dc(xs[i],40,s)+(i<n-1?ar(xs[i]+58,68):'')).join('')},
 resize:()=>`<rect x="70" y="24" width="220" height="104" rx="10" fill="none" stroke="var(--pr)" stroke-width="2" stroke-dasharray="6 5"/><rect x="110" y="48" width="130" height="80" rx="10" fill="var(--pr2)" stroke="var(--pr)" stroke-width="2"/><circle cx="140" cy="76" r="9" fill="var(--pr)"/><path d="m118 120 36-30 24 20 20-14 34 24" fill="var(--pr)" opacity=".35"/><path class="ar" d="M70 138h220M30 24v104" stroke="var(--mu)" stroke-width="1.5"/><text x="180" y="150" text-anchor="middle" font-size="12" fill="var(--mu)" font-family="sans-serif">width</text><text x="14" y="80" font-size="12" fill="var(--mu)" font-family="sans-serif" transform="rotate(-90 14 80)">height</text>`,
 text:l=>pnl(20,l[0],bars(34,62,[70,96,50,82]))+ar(160,75)+pnl(210,l[1],bars(224,62,[96,96,96,96],'var(--pr)').replace(/fill="var\(--pr\)"/g,'fill="var(--pr)" opacity=".55"')),
 diff:()=>pnl(20,'Before',bars(34,62,[96,80,96,60]))+ar(160,75)+pnl(210,'After',bars(224,62,[96,80],'var(--bd)')+`<rect x="224" y="94" width="90" height="8" rx="4" fill="var(--ok)"/><rect x="224" y="110" width="60" height="8" rx="4" fill="var(--er)"/>`),
 calc:l=>[0,1,2].map(i=>`<rect x="${24+i*112}" y="28" width="100" height="94" rx="14" fill="var(--card)" stroke="var(--bd)" stroke-width="2"/><text x="${74+i*112}" y="82" text-anchor="middle" font-size="${i===2?22:28}" font-weight="800" fill="var(--pr)" font-family="sans-serif">${[l[0],'=','✓'][i]}</text><rect x="${44+i*112}" y="98" width="60" height="8" rx="4" fill="var(--bd)"/>`).join(''),
 gen:l=>`<rect x="30" y="30" width="300" height="46" rx="12" fill="var(--card)" stroke="var(--bd)" stroke-width="2"/><text x="48" y="60" font-size="18" letter-spacing="3" fill="var(--tx)" font-family="ui-monospace,monospace">${l[0]}</text><g class="ar">${[0,1,2,3].map(i=>`<rect x="${30+i*78}" y="96" width="70" height="10" rx="5" fill="${i<4?'var(--ok)':'var(--bd)'}"/>`).join('')}</g><text x="30" y="130" font-size="12" fill="var(--mu)" font-family="sans-serif">${l[1]||'Random and ready to copy'}</text>`,
 pick:()=>`<rect x="30" y="22" width="190" height="106" rx="14" fill="var(--pr2)" stroke="var(--bd)" stroke-width="2"/><path d="m40 118 52-46 34 28 28-20 56 38z" fill="var(--pr)" opacity=".4"/><circle cx="150" cy="64" r="11" fill="none" stroke="var(--tx)" stroke-width="2.5"/><rect x="250" y="34" width="70" height="46" rx="10" fill="var(--pr)"/><text x="285" y="106" text-anchor="middle" font-size="12" font-weight="700" fill="var(--tx)" font-family="sans-serif">#3B3FD9</text><text x="285" y="124" text-anchor="middle" font-size="11" fill="var(--mu)" font-family="sans-serif">HEX · RGB · HSL</text>`,
 edit:l=>dc(50,38,l[0])+ar(130,68)+dc(220,38,l[0])+`<circle cx="276" cy="40" r="14" fill="var(--ok)"/><text x="276" y="45" text-anchor="middle" font-size="13" font-weight="800" fill="#fff" font-family="sans-serif">${l[1]}</text>`};
const AM={'image-to-text':['fmt','IMG','TXT'],'social-media-image-resizer':['resize'],'image-watermark':['edit','IMG','W'],'regex-tester':['text','a.*b','Matches'],'xml-formatter':['text','&lt;a&gt;&lt;b/&gt;','Indented'],'sql-formatter':['text','select *','Indented'],'merge-pdf':['merge','PDF'],'split-pdf':['split','PDF'],'extract-pdf-pages':['split','PDF'],'compress-pdf':['shrink','PDF'],'image-compressor':['shrink','IMG'],'image-converter':['fmt','JPG','PNG','WebP'],'jpg-to-pdf':['fmt','JPG','PDF'],'image-resizer':['resize'],'delete-pdf-pages':['edit','PDF','✕'],'rotate-pdf':['edit','PDF','↻'],'add-page-numbers':['edit','PDF','1'],'pdf-watermark':['edit','PDF','W'],'image-color-picker':['pick'],'image-to-base64':['fmt','IMG','B64'],'base64-to-image':['fmt','B64','IMG'],'word-counter':['calc','Aa'],'character-counter':['calc','123'],'case-converter':['text','aBc','ABC'],'remove-duplicate-lines':['text','A A B','A B'],'remove-extra-spaces':['text','a   b','a b'],'text-diff-checker':['diff'],'json-formatter':['text','{"a":1}','Formatted'],'json-minifier':['text','Formatted','{"a":1}'],'url-encoder-decoder':['fmt','a b','a%20b'],'base64-encoder-decoder':['fmt','Text','B64'],'html-formatter':['text','&lt;a&gt;&lt;b&gt;','Indented'],'css-formatter':['text','a{b:c}','Indented'],'javascript-formatter':['text','f(){x}','Indented'],'uuid-generator':['gen','f47ac10b-58cc','Unique IDs, one click'],'password-generator':['gen','k9#Tq!2xZp','Strength: strong'],'percentage-calculator':['calc','%'],'age-calculator':['calc','Y'],'date-difference-calculator':['calc','Δ']};
const ART=t=>{const a=AM[t.id]||['fmt','IN','OUT'];return `<svg viewBox="0 0 360 150" role="img" aria-label="${esc(t.n)} illustration">${AK[a[0]](a.slice(1))}</svg>`};
/* The page shell (heading, intro, steps, similar tools, FAQ) is server-rendered HTML (lib/html.ts).
   page() only puts the tool interface into #tool and adds the decorative illustration and icons. The extra arguments are ignored. */
function page(t,body){let el=$('#tool');if(!el){el=document.createElement('div');el.id='tool';app.appendChild(el)}el.innerHTML=body;const tin=$('.tart .tin');if(tin)tin.innerHTML=ART(t);fillIcons(app);initCars(app)}
function fillIcons(r){r.querySelectorAll('[data-ic]').forEach(e=>{if(!e.firstChild)e.innerHTML=ic({id:e.dataset.ic})});r.querySelectorAll('[data-icr]').forEach(e=>{const w=document.createElement('span');w.innerHTML=ic({id:e.dataset.icr});e.replaceWith(w.firstChild)})}
function dropzone(el,{accept,multiple,onFiles,hint}){
 el.innerHTML=`<div class="drop" tabindex="0" role="button"><div class="up">⬆</div><b>Drop your files here or browse files</b><span>${hint} · up to 50 MB each</span></div><input type="file" hidden accept="${accept}" ${multiple?'multiple':''}>`;
 const d=$('.drop',el),inp=$('input',el);
 const go=fs=>{fs=[...fs];const bad=fs.filter(f=>f.size>MAX||f.size===0);
  if(bad.length)toast('Skipped empty or oversized file: '+bad[0].name);fs=fs.filter(f=>!bad.includes(f));if(fs.length)onFiles(fs)};
 d.onclick=()=>inp.click();d.onkeydown=e=>{if(e.key==='Enter'||e.key===' ')inp.click()};
 inp.onchange=()=>{go(inp.files);inp.value=''};
 d.ondragover=e=>{e.preventDefault();d.classList.add('on')};d.ondragleave=()=>d.classList.remove('on');
 d.ondrop=e=>{e.preventDefault();d.classList.remove('on');go(e.dataTransfer.files)}}
const isPdf=f=>f.type==='application/pdf'||/\.pdf$/i.test(f.name);
const buf=f=>f.arrayBuffer();
const load=async f=>{try{return await PDFLib.PDFDocument.load(await buf(f))}catch(e){throw new Error(f.name+' could not be read. It may be corrupted or password-protected.')}};
const busy=(b,on)=>{b.disabled=on;b.textContent=on?'Working…':b.dataset.t};

function parseRanges(s,n){const out=[];for(const part of s.split(',').map(x=>x.trim()).filter(Boolean)){const m=part.match(/^(\d+)(?:\s*-\s*(\d+))?$/);if(!m)throw new Error('"'+part+'" is not a valid range. Use a format like 1-3, 5.');
 const a=+m[1],b=m[2]?+m[2]:a;if(a<1||b>n||a>b)throw new Error('Range '+part+' is outside pages 1–'+n+'.');out.push([a,b])}if(!out.length)throw new Error('Enter at least one page or range.');return out}
let pdfjs;/* UUID v4: crypto.randomUUID needs a secure (https) page, so fall back to getRandomValues, which works everywhere */
const uuid4=()=>{if(crypto.randomUUID)return crypto.randomUUID();const b=crypto.getRandomValues(new Uint8Array(16));b[6]=b[6]&15|64;b[8]=b[8]&63|128;const h=[...b].map(x=>x.toString(16).padStart(2,'0')).join('');return h.slice(0,8)+'-'+h.slice(8,12)+'-'+h.slice(12,16)+'-'+h.slice(16,20)+'-'+h.slice(20)};
const loadJs=u=>new Promise((r,j)=>{const s=document.createElement('script');s.src=u;s.onload=r;s.onerror=()=>j(new Error('Could not load a code library this tool needs. Check your internet connection and try again.'));document.head.appendChild(s)});
/* ===== PDF output safety: every generated PDF is verified before it is offered for download ===== */
async function checkPdf(bytes,pages){const u=bytes instanceof Uint8Array?bytes:new Uint8Array(bytes);
 const head=String.fromCharCode(...u.subarray(0,5)),tail=new TextDecoder('latin1').decode(u.subarray(Math.max(0,u.length-1100)));
 if(u.length<100||head!=='%PDF-'||!tail.includes('%%EOF'))throw new Error('The generated PDF was incomplete, so it was not offered for download. Please try again.');
 let d;try{d=await PDFLib.PDFDocument.load(u,{updateMetadata:false})}catch(e){throw new Error('The generated PDF could not be verified, so it was not offered for download. Please try again.')}
 if(pages!=null&&d.getPageCount()!==pages)throw new Error('The generated PDF had '+d.getPageCount()+' pages instead of '+pages+', so it was not offered for download.');
 return u}
const pdfBlob=async(bytes,pages)=>new Blob([await checkPdf(bytes,pages)],{type:'application/pdf'});
/* reads colour components and EXIF orientation from a JPEG without decoding it */
function jpegMeta(u){try{if(u[0]!==0xFF||u[1]!==0xD8)return null;let i=2,comps=0,orient=1;
 while(i+4<u.length){if(u[i]!==0xFF){i++;continue}const m=u[i+1];if(m===0xFF){i++;continue}if(m===0xD8||m===0x01||(m>=0xD0&&m<=0xD7)){i+=2;continue}const len=(u[i+2]<<8)|u[i+3];
  if(m===0xE1&&u[i+4]===0x45&&u[i+5]===0x78&&u[i+6]===0x69&&u[i+7]===0x66){const t=i+10,le=u[t]===0x49,r16=q=>le?(u[q]|(u[q+1]<<8)):((u[q]<<8)|u[q+1]),r32=q=>le?(u[q]|(u[q+1]<<8)|(u[q+2]<<16)|(u[q+3]<<24)):((u[q]<<24)|(u[q+1]<<16)|(u[q+2]<<8)|u[q+3]);
   const ifd=t+r32(t+4),n=r16(ifd);for(let k=0;k<n&&k<64;k++){const e=ifd+2+k*12;if(r16(e)===0x0112){orient=r16(e+8)||1;break}}}
  if(m>=0xC0&&m<=0xCF&&m!==0xC4&&m!==0xC8&&m!==0xCC){comps=u[i+9];break}i+=2+len}
 return{comps,orient}}catch(e){return null}}
/* embeds an image in a PDF so it looks the same as the on-screen preview (EXIF rotation, CMYK, WebP, odd PNGs) */
async function pdfImage(o,f){const ab=await buf(f);
 if(f.type==='image/jpeg'){const m=jpegMeta(new Uint8Array(ab));if(m&&(m.comps===3||m.comps===1)&&m.orient===1){try{return await o.embedJpg(ab)}catch(e){}}}
 else if(f.type==='image/png'){try{return await o.embedPng(ab)}catch(e){}}
 const im=await readImg(f),W=im.naturalWidth,H=im.naturalHeight,k=Math.min(1,8000/Math.max(W,H)),b=await enc(im,Math.max(1,Math.round(W*k)),Math.max(1,Math.round(H*k)),'image/jpeg',.92);
 if(!b)throw new Error(f.name+' could not be converted for the PDF.');return o.embedJpg(await b.arrayBuffer())}
async function optImages(bytes,q,sc,log){
 const {PDFName:N0,PDFRawStream,PDFDocument,PDFArray,PDFRef,PDFNumber}=PDFLib,N=s=>N0.of(s),doc=await PDFDocument.load(bytes,{updateMetadata:false}),pages=doc.getPageCount();
 const list=doc.context.enumerateIndirectObjects();let n=0;
 const masks=new Set();for(const [,o] of list){const d=o&&o.dict;if(!d||!d.get)continue;for(const k of ['SMask','Mask']){const v=d.get(N(k));if(v instanceof PDFRef)masks.add(v.toString())}}
 const comps=cs=>{if(cs===N('DeviceRGB'))return 3;if(cs===N('DeviceGray'))return 1;if(cs instanceof PDFArray&&cs.lookup(0)===N('ICCBased')){const st=cs.lookup(1),c=st&&st.dict&&st.dict.lookup(N('N'));return c&&c.asNumber?c.asNumber():0}return 0};
 for(const [ref,o] of list){
  if(!(o instanceof PDFRawStream))continue;const d=o.dict;
  if(d.get(N('Subtype'))!==N('Image')||d.get(N('Filter'))!==N('DCTDecode')||o.contents.length<20000)continue;
  /* leave anything we cannot replace safely exactly as it is: masks, stencils, decode arrays, CMYK/indexed colour */
  if(masks.has(ref.toString())||d.has(N('Mask'))||d.has(N('Decode'))||d.has(N('ImageMask'))||d.has(N('SMaskInData')))continue;
  const cc=comps(d.lookup(N('ColorSpace'))),jm=jpegMeta(o.contents);
  if(!(cc===3||cc===1)||!jm||jm.comps!==cc||jm.orient!==1)continue;
  try{log('Optimizing image '+(++n));const bm=await createImageBitmap(new Blob([o.contents],{type:'image/jpeg'}));
   const w=Math.max(1,Math.round(bm.width*sc)),h=Math.max(1,Math.round(bm.height*sc)),c=document.createElement('canvas');c.width=w;c.height=h;
   const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,w,h);x.drawImage(bm,0,0,w,h);bm.close();
   const b=await new Promise(r=>c.toBlob(r,'image/jpeg',q));if(!b||b.size>o.contents.length*0.9){n--;continue}
   const nd=d.clone(doc.context);['Length','DecodeParms','Decode','Filter','ColorSpace','Width','Height','BitsPerComponent'].forEach(k=>nd.delete(N(k)));
   nd.set(N('Width'),PDFNumber.of(w));nd.set(N('Height'),PDFNumber.of(h));nd.set(N('ColorSpace'),N('DeviceRGB'));nd.set(N('BitsPerComponent'),PDFNumber.of(8));nd.set(N('Filter'),N('DCTDecode'));
   doc.context.assign(ref,PDFRawStream.of(nd,new Uint8Array(await b.arrayBuffer())))}catch(e){n--}}
 return{bytes:await doc.save({useObjectStreams:true}),n,pages}}
async function rasterize(bytes,q,log){
 if(!window.pdfjsLib)await loadJs('https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.min.js');
 pdfjsLib.GlobalWorkerOptions.workerSrc='https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';
 const src=await pdfjsLib.getDocument({data:bytes.slice()}).promise,o=await PDFLib.PDFDocument.create(),pc=src.numPages;
 for(let i=1;i<=src.numPages;i++){log('Rendering page '+i+' of '+src.numPages);const p=await src.getPage(i),v0=p.getViewport({scale:1}),v=p.getViewport({scale:Math.min(1.4,6000/Math.max(v0.width,v0.height))}),c=document.createElement('canvas');c.width=Math.ceil(v.width);c.height=Math.ceil(v.height);
  const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);await p.render({canvasContext:x,viewport:v}).promise;
  const jb=await new Promise(r=>c.toBlob(r,'image/jpeg',q));if(!jb)throw new Error('Page '+i+' is too large to rebuild as an image.');const im=await o.embedJpg(await jb.arrayBuffer()),b=p.getViewport({scale:1});
  o.addPage([b.width,b.height]).drawImage(im,{x:0,y:0,width:b.width,height:b.height})}
 return{bytes:await o.save(),pages:pc}}
function compress(t){
 page(t,'<div class="panel" id="z"></div><div id="out"></div>',['Add a PDF.','Choose a method and level.','Compress, compare sizes, then download only if it got smaller.'],['Which method should I use?','"Keep text" recompresses the large JPEG photos inside the PDF and tidies the file structure, so text stays selectable. "Scanned PDF" rebuilds every page as an image: it shrinks scans a lot, but text becomes non-selectable. PDFs that are mostly text are already small and often cannot be reduced much; the result is shown honestly.']);
 const z=$('#z');dropzone(z,{accept:'.pdf,application/pdf',multiple:false,hint:'One PDF file',onFiles:([f])=>{
  if(!isPdf(f))return toast('Please choose a PDF.');
  z.innerHTML=`<div class="file"><span class="n">${esc(f.name)}</span><small>Original: ${sz(f.size)}</small></div>
  <div class="row"><label>Method<select id="md"><option value="img">Keep text (recompress images)</option><option value="ras">Scanned PDF (rebuild pages as images)</option></select></label>
  <label>Level<select id="ql"><option value="0.65" data-s="0.75">Balanced</option><option value="0.45" data-s="0.6">Smaller file</option><option value="0.8" data-s="0.9">Better quality</option></select></label></div>
  <div class="row"><button class="pri" id="go" data-t="Compress PDF">Compress PDF</button><button id="rs">Choose another file</button></div><div id="pg" class="note" aria-live="polite"></div>`;
  $('#rs').onclick=()=>location.reload();const go=$('#go'),log=m=>$('#pg').textContent=m;
  const result=(blob,note)=>{const d=(1-blob.size/f.size)*100;return `<div class="panel"><div class="stats"><div class="stat"><b>${sz(f.size)}</b><small>Original</small></div><div class="stat"><b>${sz(blob.size)}</b><small>Result</small></div><div class="stat"><b class="${d>0?'ok':'er'}">${d>0?'−'+d.toFixed(0)+'%':'+'+Math.abs(d).toFixed(0)+'%'}</b><small>${d>0?'Smaller':'Larger'}</small></div></div><p class="${d>0?'ok':'er'}" style="margin-top:12px">${d>0?'Reduced by '+d.toFixed(0)+'%. '+note:(d<0?'No reduction: this result is '+Math.abs(d).toFixed(0)+'% larger. ':'No reduction: the file is already the same size. ')+note+' This PDF is probably already optimized. If it is a scan, try the Scanned PDF method.'}</p>${d>0?mk(blob,'compressed.pdf'):''}</div>`};
  go.onclick=async()=>{busy(go,1);cleanup();$('#out').innerHTML='';try{
   const bytes=new Uint8Array(await buf(f)),q=+$('#ql').value,sc=+$('#ql').selectedOptions[0].dataset.s;let out,note='',pc;
   if($('#md').value==='img'){const r=await optImages(bytes,q,sc,log);out=r.bytes;pc=r.pages;note=r.n?`Recompressed ${r.n} image${r.n>1?'s':''}.`:'No large JPEG images were found to recompress.'}
   else{const r=await rasterize(bytes,q,log);out=r.bytes;pc=r.pages}
   log('Checking the result…');const blob=await pdfBlob(out,pc);log('');
   $('#out').innerHTML=result(blob,note)}
   catch(e){$('#out').innerHTML=`<p class="er">${esc(e.message||'Could not process this PDF. It may be corrupted or password-protected.')}</p>`}busy(go,0)};
  /* private development pilot: this global never exists on the published site (backend/FRONTEND_INTEGRATION.md) */
  if(window.toolnestPdfPilot)window.toolnestPdfPilot({file:f,button:go,change:$('#rs'),out:$('#out'),browserOnly:()=>$('#md').value==='ras',parameters:()=>({level:['balanced','small','quality'][$('#ql').selectedIndex]}),finish:async b=>{cleanup();const n=await load(f).then(d=>d.getPageCount(),()=>null);return result(await pdfBlob(await buf(b),n),'')},local:go.onclick})}})}
function readImg(f){return new Promise((r,j)=>{const u=URL.createObjectURL(f),im=new Image();im.onload=()=>{URL.revokeObjectURL(u);r(im)};im.onerror=()=>{URL.revokeObjectURL(u);j(new Error('This image could not be read.'))};im.src=u})}
const enc=(im,w,h,type,q)=>new Promise(r=>{const c=document.createElement('canvas');c.width=w;c.height=h;const x=c.getContext('2d');if(type==='image/jpeg'){x.fillStyle='#fff';x.fillRect(0,0,w,h)}x.drawImage(im,0,0,w,h);c.toBlob(b=>r(b),type,q)});
const EXT={'image/jpeg':'jpg','image/png':'png','image/webp':'webp'};
function words(t){
 page(t,`<div class="panel"><textarea id="tx" placeholder="Type or paste your text here" aria-label="Text"></textarea><div class="row"><button id="cp">Copy text</button><button id="cl">Clear</button></div><div class="stats" id="st"></div></div>`,['Type or paste text.','Read the counts as they update.','Use Copy or Clear when finished.'],['How is a word counted?','Any run of characters separated by spaces. Reading time assumes 200 words per minute.']);
 const tx=$('#tx'),up=()=>{const s=tx.value,w=(s.trim().match(/\S+/g)||[]).length,sen=(s.match(/[^.!?]+[.!?]+|[^.!?]+$/g)||[]).filter(x=>x.trim()).length,p=s.split(/\n\s*\n/).filter(x=>x.trim()).length,m=w/200;
  const v=[['Words',w],['Characters',s.length],['No spaces',s.replace(/\s/g,'').length],['Sentences',sen],['Paragraphs',p],['Reading time',w?(m<1?'<1 min':Math.ceil(m)+' min'):'0 min']];
  $('#st').innerHTML=v.map(a=>`<div class="stat"><b>${a[1]}</b><small>${a[0]}</small></div>`).join('')};
 tx.oninput=up;up();$('#cl').onclick=()=>{if(!tx.value||confirm('Clear all text?')){tx.value='';up()}};
 $('#cp').onclick=()=>navigator.clipboard.writeText(tx.value).then(()=>toast('Copied to clipboard'),()=>toast('Copy was blocked by your browser'))}

function json(t){
 page(t,`<div class="panel"><textarea id="jt" placeholder='{"name":"ToolNest"}' aria-label="JSON input" spellcheck="false"></textarea>
 <div class="row"><label>Indent<select id="in"><option>2</option><option>4</option><option value="tab">Tab</option></select></label></div>
 <div class="row"><button class="pri" id="f">Format</button><button id="v">Validate</button><button id="m">Minify</button><button id="cp">Copy</button><button id="cl">Clear</button></div><div id="msg" aria-live="polite"></div></div>`,['Paste JSON.','Choose Format, Validate or Minify.','Copy the result.'],['What do the errors mean?','The message comes from your browser’s JSON parser and usually points to the position of the problem, such as a missing comma or quote.']);
 const jt=$('#jt'),msg=$('#msg'),run=(fn,ok)=>{try{const o=JSON.parse(jt.value);if(fn)jt.value=fn(o);msg.innerHTML=`<p class="ok">${ok}</p>`}catch(e){msg.innerHTML=`<p class="er">Invalid JSON: ${esc(e.message)}</p>`}};
 $('#f').onclick=()=>run(o=>JSON.stringify(o,null,$('#in').value==='tab'?'\t':+$('#in').value),'Formatted.');
 $('#v').onclick=()=>run(null,'Valid JSON.');$('#m').onclick=()=>run(o=>JSON.stringify(o),'Minified.');
 $('#cl').onclick=()=>{if(!jt.value||confirm('Clear the input?')){jt.value='';msg.innerHTML=''}};
 $('#cp').onclick=()=>navigator.clipboard.writeText(jt.value).then(()=>toast('Copied to clipboard'),()=>toast('Copy was blocked by your browser'))}

const IMPL={'merge-pdf':merge,'compress-pdf':compress,'image-converter':imgTool,'image-compressor':imgTool,'image-resizer':imgTool,'word-counter':words,'json-formatter':json};
const CP=s=>navigator.clipboard.writeText(s).then(()=>toast('Copied'),()=>toast('Copy was blocked by your browser'));
document.addEventListener('click',e=>{const c=e.target.closest('[data-cp]');if(c)CP(c.dataset.cp)});
/* Tool menu on phones and tablets: search plus one collapsible group per category. Built on first use, after React has hydrated the header. */
const mb=$('#mb');
function buildMenu(){const p=location.pathname,cur=T.find(t=>p==='/'+t.id+'/'),here=h=>p===h?' aria-current="page"':'',m=document.createElement('nav');m.className='mnav';m.id='mnav';m.setAttribute('aria-label','All tools by category');
 m.innerHTML=`<input class="search" type="search" placeholder="Search ${T.length} tools" aria-label="Search tools" autocomplete="off"><a class="mn-all" href="/tools/"${here('/tools/')}>Browse all tools →</a>${Object.keys(CS).map(k=>{const l=T.filter(t=>t.c===k),h='/'+CS[k]+'/';return `<details data-c="${k}"${cur?.c===k||p===h?' open':''}><summary><span class="dotc"></span>${CAT[k]}<small>${l.length}</small></summary><div class="mn-l">${l.map(t=>`<a href="/${t.id}/"${here('/'+t.id+'/')}><span class="ic">${ic(t)}</span>${t.n}</a>`).join('')}<a class="mn-v" href="${h}"${here(h)}>View all ${CAT[k]} →</a></div></details>`}).join('')}<p class="note" role="status" hidden>No tools found. Try a different word.</p>`;
 const q=$('.search',m),gs=[...m.querySelectorAll('details')],was=gs.map(g=>g.open);let on=false;
 q.oninput=()=>{const w=q.value.toLowerCase().split(/\s+/).filter(Boolean);let n=0;if(w.length&&!on)gs.forEach((g,i)=>was[i]=g.open);
  gs.forEach((g,i)=>{let c=0;g.querySelectorAll('.mn-l a:not(.mn-v)').forEach(a=>{const t=T.find(x=>a.pathname==='/'+x.id+'/'),s=(t.n+' '+t.d+' '+CAT[t.c]).toLowerCase(),ok=w.every(x=>s.includes(x));a.hidden=!ok;c+=ok});n+=c;g.hidden=!c;$('small',g).textContent=c;$('.mn-v',g).hidden=w.length>0;if(w.length)g.open=c>0;else if(on)g.open=was[i]});
  on=w.length>0;$('.note',m).hidden=n>0};
 $('.nav').appendChild(m);mb.setAttribute('aria-controls','mnav')}
function menu(open){if(open&&!$('#mnav'))buildMenu();$('.nav').classList.toggle('open',open);mb.setAttribute('aria-expanded',open);mb.setAttribute('aria-label',open?'Close menu':'Open menu')}
if(mb){mb.onclick=()=>menu(!$('.nav').classList.contains('open'));document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('.nav.open')){menu(false);mb.focus()}})}
const dlText=(s,n)=>{const u=URL.createObjectURL(new Blob([s],{type:'text/plain'}));urls.push(u);const a=document.createElement('a');a.href=u;a.download=n;a.click()};
const pgs=(s,n)=>{const set=new Set();parseRanges(s,n).forEach(([a,b])=>{for(let i=a;i<=b;i++)set.add(i-1)});return[...set].sort((x,y)=>x-y)};
function tx(t,o){page(t,`<div class="panel"><div class="two"><label>${o.lab||'Input'}<textarea id="i"></textarea></label><label>Output<textarea id="o" readonly></textarea></label></div>${o.opts||''}<div class="row">${o.btns.map((b,k)=>`<button ${k?'':'class="pri"'} data-k="${k}">${b[0]}</button>`).join('')}<button id="cp">Copy output</button><button id="dl">Download</button><button id="cl">Clear</button></div><div id="msg" aria-live="polite"></div></div>`,['Paste or type your input.','Choose an action.','Copy or download the result.'],o.faq||['Is my text uploaded?','No. It is processed in your browser.']);
 const i=$('#i'),out=$('#o'),m=$('#msg');
 document.querySelectorAll('[data-k]').forEach(b=>b.onclick=async()=>{try{out.value=await o.btns[b.dataset.k][1](i.value);m.innerHTML=''}catch(e){m.innerHTML=`<p class="er">${esc(e.message)}</p>`}});
 $('#cp').onclick=()=>out.value?CP(out.value):toast('Nothing to copy');$('#dl').onclick=()=>out.value?dlText(out.value,t.id+(o.ext||'.txt')):toast('Nothing to download');
 $('#cl').onclick=()=>{if(!i.value&&!out.value||confirm('Clear input and output?')){i.value=out.value='';m.innerHTML=''}}}
function diffTool(t){page(t,`<div class="panel"><div class="two"><label>Original<textarea id="a"></textarea></label><label>Changed<textarea id="b"></textarea></label></div><div class="row"><button class="pri" id="go">Compare</button></div><div id="out"></div></div>`,['Paste the original text on the left.','Paste the changed text on the right.','Click Compare. Green lines were added, red lines removed.'],['How are changes shown?','Line by line. An edited line appears as one removed line and one added line.']);
 $('#go').onclick=()=>{const A=$('#a').value.split('\n'),B=$('#b').value.split('\n'),n=A.length,m=B.length;if(n*m>4e6)return toast('Texts are too long to compare here.');
  const L=Array.from({length:n+1},()=>new Uint16Array(m+1));for(let i=n-1;i>=0;i--)for(let j=m-1;j>=0;j--)L[i][j]=A[i]===B[j]?L[i+1][j+1]+1:Math.max(L[i+1][j],L[i][j+1]);
  let i=0,j=0,h='',ad=0,de=0;while(i<n||j<m){if(i<n&&j<m&&A[i]===B[j]){h+=`<div class="df">${esc(A[i])||'&nbsp;'}</div>`;i++;j++}else if(j<m&&(i===n||L[i][j+1]>=L[i+1][j])){h+=`<div class="df ad">+ ${esc(B[j++])}</div>`;ad++}else{h+=`<div class="df de">− ${esc(A[i++])}</div>`;de++}}
  $('#out').innerHTML=(ad||de?`<p>${ad} lines added, ${de} removed</p>`:'<p class="ok">The texts are identical.</p>')+h}}
function calc(t,o){page(t,`<div class="panel"><div class="row">${o.f.map(([id,l,ty,v,ex])=>`<label>${l}<input id="${id}" type="${ty}" ${v!==''&&ty!=='checkbox'?`value="${v}"`:''} ${ex||''}></label>`).join('')}</div><div class="row"><button class="pri" id="go">${o.b||'Calculate'}</button></div><div id="r2" aria-live="polite"></div></div>`,o.how,o.faq);
 $('#go').onclick=()=>{try{$('#r2').innerHTML=o.run(id=>$('#'+id))}catch(e){$('#r2').innerHTML=`<p class="er">${esc(e.message)}</p>`}}}
const ymd=(a,b)=>{let y=b.getFullYear()-a.getFullYear(),m=b.getMonth()-a.getMonth(),d=b.getDate()-a.getDate();let pm=b.getMonth(),py=b.getFullYear();while(d<0){pm--;if(pm<0){pm=11;py--}d+=new Date(py,pm+1,0).getDate();m--}if(m<0){y--;m+=12}return[y,m,d]};
const dt=v=>{if(!v)throw new Error('Please choose both dates.');return new Date(v+'T00:00:00')};
const today=()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')};
const rnd=n=>{const m=Math.floor(2**32/n)*n;let x;do{x=crypto.getRandomValues(new Uint32Array(1))[0]}while(x>=m);return x%n};
const rgI=n=>`<label>Pages<input id="rg" value="1-${n}" placeholder="1-3, 5"></label>`;
const sub=async(d,idx)=>{const o=await PDFLib.PDFDocument.create();(await o.copyPages(d,idx)).forEach(p=>o.addPage(p));return o};
function toB64(t){page(t,'<div class="panel" id="z"></div>',['Add an image.','Copy the Base64 data URL or download it as a text file.'],['Why is the text longer than the file?','Base64 makes data about one third larger.']);const z=$('#z');dropzone(z,{accept:'image/*',multiple:false,hint:'Any image',onFiles:([f])=>{if(!f.type.startsWith('image/'))return toast('Please choose an image.');const r=new FileReader();r.onerror=()=>toast('Could not read the file.');r.onload=()=>{const s=r.result;
 z.innerHTML=`<div class="file"><span class="n">${esc(f.name)}</span><small>${sz(f.size)} → ${sz(s.length)} of text</small></div><textarea id="o" readonly></textarea><div class="row"><button class="pri" id="cp">Copy</button><button id="dl">Download .txt</button><button id="rs">Choose another</button></div>`;$('#o').value=s;$('#cp').onclick=()=>CP(s);$('#dl').onclick=()=>dlText(s,f.name+'.txt');$('#rs').onclick=()=>location.reload()};r.readAsDataURL(f)}})}
const bf=(f,g)=>async s=>{if(!s.trim())throw new Error('Enter some code first.');if(!window[g])await loadJs('https://cdnjs.cloudflare.com/ajax/libs/js-beautify/1.15.1/'+f);return window[g](s,{indent_size:2})};
const b64e=s=>{let b='';new TextEncoder().encode(s).forEach(c=>b+=String.fromCharCode(c));return btoa(b)};
const b64d=s=>{try{return new TextDecoder('utf-8',{fatal:true}).decode(Uint8Array.from(atob(s.trim()),c=>c.charCodeAt(0)))}catch(e){throw new Error('This is not valid Base64 text.')}};
const ex=(s,f)=>{try{return f(s)}catch(e){throw new Error('Invalid input: '+e.message)}};
const PDFH=(how,faq)=>({how,faq});
Object.assign(IMPL,{
'jpg-to-pdf':jpg2pdf,'image-color-picker':picker,'image-to-base64':toB64,'base64-to-image':fromB64,'character-counter':t=>words(t),'text-diff-checker':diffTool,
'case-converter':t=>tx(t,{btns:[['UPPERCASE',s=>s.toUpperCase()],['lowercase',s=>s.toLowerCase()],['Title Case',s=>s.toLowerCase().replace(/\b\w/g,c=>c.toUpperCase())],['Sentence case',s=>s.toLowerCase().replace(/(^\s*|[.!?]\s+)([a-z])/g,(m,a,b)=>a+b.toUpperCase())],['aLtErNaTiNg',s=>[...s].map((c,k)=>k%2?c.toLowerCase():c.toUpperCase()).join('')]]}),
'remove-duplicate-lines':t=>tx(t,{btns:[['Remove duplicates',s=>[...new Set(s.split('\n'))].join('\n')]]}),
'remove-extra-spaces':t=>tx(t,{btns:[['Clean text',s=>s.replace(/[ \t]+/g,' ').replace(/ ?\n ?/g,'\n').replace(/\n{3,}/g,'\n\n').trim()]]}),
'json-minifier':t=>tx(t,{lab:'JSON',btns:[['Minify',s=>ex(s,x=>JSON.stringify(JSON.parse(x)))]]}),
'url-encoder-decoder':t=>tx(t,{btns:[['Encode component',s=>encodeURIComponent(s)],['Decode component',s=>ex(s,decodeURIComponent)],['Encode full URL',s=>encodeURI(s)],['Decode full URL',s=>ex(s,decodeURI)]]}),
'base64-encoder-decoder':t=>tx(t,{btns:[['Encode',b64e],['Decode',b64d]]}),
'html-formatter':t=>tx(t,{lab:'HTML',btns:[['Format HTML',bf('beautify-html.min.js','html_beautify')]],faq:['Does this need internet?','The formatter library loads from a CDN the first time you use it.']}),
'css-formatter':t=>tx(t,{lab:'CSS',btns:[['Format CSS',bf('beautify-css.min.js','css_beautify')]],faq:['Does this need internet?','The formatter library loads from a CDN the first time you use it.']}),
'javascript-formatter':t=>tx(t,{lab:'JavaScript',btns:[['Format JavaScript',bf('beautify.min.js','js_beautify')]],faq:['Does this need internet?','The formatter library loads from a CDN the first time you use it.']}),
'uuid-generator':t=>tx(t,{lab:'How many UUIDs? (1–500, default 5)',btns:[['Generate',s=>Array.from({length:Math.min(Math.max(parseInt(s)||5,1),500)},uuid4).join('\n')]],faq:['How are UUIDs made?','With your browser’s crypto.randomUUID (version 4).']}),
'password-generator':t=>calc(t,{b:'Generate password',f:[['len','Length (8–128)','number','16','min="8" max="128"'],['up','Uppercase','checkbox','','checked'],['lo','Lowercase','checkbox','','checked'],['nu','Numbers','checkbox','','checked'],['sy','Symbols','checkbox','','checked']],how:['Set the length and character types.','Click Generate.','Copy the password.'],faq:['Is it secure?','Passwords are made in your browser with cryptographically secure random numbers and never sent anywhere.'],
 run:g=>{const n=Math.round(+g('len').value);if(!(n>=8&&n<=128))throw new Error('Length must be between 8 and 128.');const sets=[[g('up'),'ABCDEFGHIJKLMNOPQRSTUVWXYZ'],[g('lo'),'abcdefghijklmnopqrstuvwxyz'],[g('nu'),'0123456789'],[g('sy'),'!@#$%^&*()-_=+[]{};:,.?']].filter(a=>a[0].checked).map(a=>a[1]);if(!sets.length)throw new Error('Choose at least one character type.');
  const all=sets.join(''),p=sets.map(s=>s[rnd(s.length)]);while(p.length<n)p.push(all[rnd(all.length)]);for(let i=p.length-1;i>0;i--){const k=rnd(i+1);[p[i],p[k]]=[p[k],p[i]]}const pw=p.join('');return `<p><code style="font-size:18px;word-break:break-all">${esc(pw)}</code></p><button class="pri" data-cp="${esc(pw)}">Copy password</button>`}}),
'percentage-calculator':t=>calc(t,{f:[['a','Value A','number','','step="any"'],['b','Value B','number','','step="any"']],how:['Enter two numbers.','Click Calculate.','Read all four results.'],faq:['Which results are shown?','A% of B, A as a percent of B, the percent change from A to B, and the percent difference.'],
 run:g=>{const a=parseFloat(g('a').value),b=parseFloat(g('b').value);if(isNaN(a)||isNaN(b))throw new Error('Enter both numbers.');const f=(v,u='')=>isFinite(v)?+v.toFixed(4)+u:'undefined (division by zero)';
  return `<div class="stats"><div class="stat"><b>${f(a*b/100)}</b><small>${a}% of ${b}</small></div><div class="stat"><b>${f(a/b*100,'%')}</b><small>${a} as % of ${b}</small></div><div class="stat"><b>${f((b-a)/Math.abs(a)*100,'%')}</b><small>change from ${a} to ${b}</small></div><div class="stat"><b>${f(Math.abs(a-b)/((a+b)/2)*100,'%')}</b><small>percent difference</small></div></div>`}}),
'age-calculator':t=>calc(t,{f:[['d1','Date of birth','date','','max="'+today()+'"'],['d2','Age at date','date',today()]],how:['Choose the date of birth.','Keep today or pick another date.','Calculate.'],faq:['How are months counted?','Calendar months; days borrow from the previous month.'],
 run:g=>{const a=dt(g('d1').value),b=dt(g('d2').value);if(b<a)throw new Error('The reference date is before the date of birth.');const[y,m,d]=ymd(a,b);return `<p class="ok" style="font-size:20px"><b>${y}</b> years, <b>${m}</b> months, <b>${d}</b> days</p><p class="note">${Math.round((b-a)/864e5).toLocaleString()} days in total</p>`}}),
'date-difference-calculator':t=>calc(t,{f:[['d1','Start date','date',today()],['d2','End date','date',today()]],how:['Pick two dates.','Calculate.'],faq:['Does order matter?','No. If the first date is later, the dates are swapped.'],
 run:g=>{let a=dt(g('d1').value),b=dt(g('d2').value);if(b<a)[a,b]=[b,a];const[y,m,d]=ymd(a,b),D=Math.round((b-a)/864e5);return `<p class="ok" style="font-size:20px"><b>${y}</b> years, <b>${m}</b> months, <b>${d}</b> days</p><p class="note">${D.toLocaleString()} days = ${Math.floor(D/7)} weeks and ${D%7} days</p>`}}),
});
async function canEnc(ty){const c=document.createElement('canvas');c.width=c.height=1;const b=await new Promise(r=>c.toBlob(r,ty));return !!b&&b.type===ty}
const mkc=(im,w,h,flat)=>{const c=document.createElement('canvas');c.width=w;c.height=h;const x=c.getContext('2d',{willReadFrequently:true});if(flat){x.fillStyle='#fff';x.fillRect(0,0,w,h)}x.drawImage(im,0,0,w,h);return c};
async function encImg(im,f,q){const w=im.naturalWidth||im.width||512,h=im.naturalHeight||im.height||512;
 if(f==='bmp'){const d=mkc(im,w,h,1).getContext('2d').getImageData(0,0,w,h).data,n=w*h*4,u=new Uint8Array(54+n),v=new DataView(u.buffer);u[0]=66;u[1]=77;v.setUint32(2,54+n,true);v.setUint32(10,54,true);v.setUint32(14,40,true);v.setInt32(18,w,true);v.setInt32(22,-h,true);v.setUint16(26,1,true);v.setUint16(28,32,true);v.setUint32(34,n,true);for(let i=0;i<w*h;i++){u[54+i*4]=d[i*4+2];u[55+i*4]=d[i*4+1];u[56+i*4]=d[i*4];u[57+i*4]=255}return new Blob([u],{type:'image/bmp'})}
 if(f==='ico'){const s=Math.min(1,256/Math.max(w,h)),iw=Math.max(1,Math.round(w*s)),ih=Math.max(1,Math.round(h*s)),pb=await new Promise(r=>mkc(im,iw,ih).toBlob(r,'image/png')),p=new Uint8Array(await pb.arrayBuffer()),u=new Uint8Array(22+p.length),v=new DataView(u.buffer);v.setUint16(2,1,true);v.setUint16(4,1,true);u[6]=iw&255;u[7]=ih&255;v.setUint16(10,1,true);v.setUint16(12,32,true);v.setUint32(14,p.length,true);v.setUint32(18,22,true);u.set(p,22);return new Blob([u],{type:'image/x-icon'})}
 const ty={png:'image/png',jpg:'image/jpeg',webp:'image/webp',avif:'image/avif'}[f],b=await new Promise(r=>mkc(im,w,h,f==='jpg').toBlob(r,ty,q));if(!b||b.type!==ty)throw new Error('This browser cannot create '+f.toUpperCase()+' files.');return b}
/* ===== v6: shared layout helpers, PDF page-preview engine ===== */
const sn=(n,t)=>`<div class="sn">${n?`<i>${n}</i>`:''}${t}</div>`;
const bx=(n,t,h,x='')=>`<div class="box"${x}>${t?sn(n,t):''}${h}</div>`;
const zmB='<span class="zm"><button type="button" data-z="-" aria-label="Zoom out">−</button><span class="zl">100%</span><button type="button" data-z="+" aria-label="Zoom in">+</button></span>';
function zoom(root,host,start=150){let z=start;const ap=()=>{host.style.setProperty('--z',z+'px');const l=$('.zl',root);if(l)l.textContent=Math.round(z/start*100)+'%'};ap();
 root.querySelectorAll('[data-z]').forEach(b=>b.onclick=()=>{z=Math.max(90,Math.min(300,z+(b.dataset.z==='+'?30:-30)));ap()})}
const debounce=(f,ms)=>{let t;return(...a)=>{clearTimeout(t);t=setTimeout(()=>f(...a),ms)}};
const PJV='https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/';
async function pjs(){if(!window.pdfjsLib)await loadJs(PJV+'pdf.min.js');pdfjsLib.GlobalWorkerOptions.workerSrc=PJV+'pdf.worker.min.js';return pdfjsLib}
const DOCS={};let DID=0,rq=Promise.resolve();const TC=new Map();
const queue=fn=>{const p=rq.then(fn);rq=p.then(()=>{},()=>{});return p};
async function openDoc(ab){const L=await pjs(),doc=await L.getDocument({data:new Uint8Array(ab.slice(0))}).promise,id=++DID;return DOCS[id]={id,doc,n:doc.numPages}}
async function pcanvas(doc,i,w,rot=0){const p=await doc.getPage(i),r=((p.rotate||0)+rot)%360,v0=p.getViewport({scale:1,rotation:r}),v=p.getViewport({scale:w/v0.width,rotation:r}),c=document.createElement('canvas');c.width=Math.ceil(v.width);c.height=Math.ceil(v.height);
 const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);await p.render({canvasContext:x,viewport:v}).promise;return c}
function thumb(d,i,rot=0,w=360){const k=d.id+'|'+i+'|'+rot+'|'+w;if(!TC.has(k))TC.set(k,queue(async()=>{const c=await pcanvas(d.doc,i,w,rot);return{u:c.toDataURL('image/jpeg',.82),w:c.width,h:c.height}}).catch(e=>{TC.delete(k);throw e}));return TC.get(k)}
let IO=null;
function lazy(root){if(IO)IO.disconnect();
 const pend=[...root.querySelectorAll('img[data-d]')].filter(im=>im.dataset.k!==im.dataset.i+'|'+(im.dataset.r||0));
 const load=im=>{const d=DOCS[im.dataset.d];if(!d)return;const key=im.dataset.i+'|'+(im.dataset.r||0);thumb(d,+im.dataset.i,+im.dataset.r||0).then(r=>{if(im.dataset.i+'|'+(im.dataset.r||0)!==key)return;im.dataset.k=key;im.src=r.u;const pi=im.parentNode;pi.classList.add('ld');pi.style.aspectRatio=r.w+'/'+r.h}).catch(()=>im.parentNode.classList.add('ld'))};
 if(!('IntersectionObserver' in window)){pend.forEach(load);return}
 IO=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){IO.unobserve(e.target);load(e.target)}}),{rootMargin:'300px'});pend.forEach(i=>IO.observe(i))}
function dnd(host,mv){let from=null;host.querySelectorAll('[data-k]').forEach(el=>{if(!el.classList.contains('pt'))return;el.draggable=true;
 el.ondragstart=e=>{from=+el.dataset.k;el.classList.add('drg');e.dataTransfer.effectAllowed='move';try{e.dataTransfer.setData('text/plain',''+from)}catch(x){}};
 el.ondragend=()=>{el.classList.remove('drg');host.querySelectorAll('.ovr').forEach(x=>x.classList.remove('ovr'));from=null};
 el.ondragover=e=>{if(from===null)return;e.preventDefault();el.classList.add('ovr')};el.ondragleave=()=>el.classList.remove('ovr');
 el.ondrop=e=>{e.preventDefault();const to=+el.dataset.k;if(from!==null&&from!==to)mv(from,to);from=null}})}
const runs=a=>{a=[...a].sort((x,y)=>x-y);const o=[];for(let i=0;i<a.length;){let j=i;while(j+1<a.length&&a[j+1]===a[j]+1)j++;o.push(a[i]===a[j]?''+(a[i]+1):(a[i]+1)+'-'+(a[j]+1));i=j+1}return o.join(', ')};
const safeSel=(s,n)=>{if(!s.trim())return new Set();try{return new Set(pgs(s,n))}catch(e){return null}};

/* generic single-PDF tool: left = upload + settings + download, right = live preview */
function pdfShell(t,o){
 page(t,'<div id="z"></div>',o.how,o.faq);const z=$('#z');
 const pick=()=>{cleanup();z.innerHTML=`<div class="sm"><div>${bx(1,'Upload PDF','<div id="dz"></div>')}</div><div>${bx(0,'',`<div class="pvh"><span>${o.pv}</span></div><div class="pv"><p>Upload a PDF to see its pages here.</p></div>`)}</div></div>`;
  dropzone($('#dz'),{accept:'.pdf,application/pdf',multiple:false,hint:'One PDF file',onFiles:async([f])=>{if(!isPdf(f))return toast('Please choose a PDF.');
   let lib;try{lib=await load(f)}catch(e){return toast(e.message)}const n=lib.getPageCount();
   z.innerHTML=`<div class="sm"><div>${bx(1,'Upload PDF',`<div class="file"><span class="n">${esc(f.name)}</span><small>${n} page${n>1?'s':''} · ${sz(f.size)}</small></div><div class="row"><button id="rs">Change file</button></div>`)}${bx(2,o.s2,o.opts(n),' id="s2"')}${bx(3,'Download',`<div class="row"><button class="pri" id="go" data-t="${o.btn}">${o.btn}</button></div><div id="out"></div>`)}</div><div>${bx(0,'',`<div class="pvh"><span>${o.pv}</span>${o.zm?zmB:''}</div><div id="pvb" class="pvb"><p class="note">Loading preview…</p></div>`)}</div></div>`;
   $('#rs').onclick=pick;const pv=$('#pvb');if(o.zm)zoom(pv.parentNode,pv);
   const go=$('#go');go.onclick=async()=>{busy(go,1);cleanup();try{$('#out').innerHTML=await o.go(await load(f),n,id=>$('#'+id))}catch(e){$('#out').innerHTML=`<p class="er">${esc(e.message)}</p>`}busy(go,0)};
   if(o.pilot)o.pilot(f,n,go);
   let d=null;try{d=await openDoc(await buf(f))}catch(e){}
   if(!d)pv.innerHTML='<p class="note">Page previews could not load (the PDF reader library needs an internet connection). The tool still works.</p>';
   else{try{o.init({n,d,pv,f})}catch(e){pv.innerHTML='<p class="er">Preview failed: '+esc(e.message)+'</p>'}}
}})};
 pick()}
const one=(name,fn)=>async(lib,n,g)=>{const r=await fn(lib,n,g),b=await pdfBlob(await r.save(),r.getPageCount());return `<p class="ok">Done: ${r.getPageCount()} pages.</p>${mk(b,name)}`};

/* private development pilot: this global never exists on the published site (backend/FRONTEND_INTEGRATION.md).
   settings(n) gives what to send and k, the pages to expect: kept from the click, as the selection can change meanwhile */
const pilot=(name,settings)=>(f,n,go)=>{let k;if(window.toolnestPdfPilot)window.toolnestPdfPilot({file:f,button:go,change:$('#rs'),out:$('#out'),parameters:()=>{const s=settings(n);k=s.k;return s.send},finish:async b=>{const c=k;cleanup();return `<p class="ok">Done: ${c} pages.</p>${mk(await pdfBlob(await buf(b),c),name)}`},local:go.onclick})};

/* thumbnails you can click to select (split / extract / delete / rotate) */
function selInit(c,m){const {n,d,pv}=c,rg=$('#rg');let sel=new Set();
 pv.innerHTML=`<div class="row" style="margin-top:0"><button type="button" id="sa">Select all</button><button type="button" id="sx">Clear</button><span class="note" id="sc"></span></div><div class="pgrid" id="pg">${Array.from({length:n},(_,i)=>`<div class="pt" data-i="${i}" role="button" tabindex="0" aria-pressed="false" aria-label="Page ${i+1}"><div class="pi">${d?`<img data-d="${d.id}" data-i="${i+1}" data-r="0" alt="" draggable="false">`:''}<span class="ck">${m==='delete'?'✕':'✓'}</span></div><span class="pn">${i+1}</span></div>`).join('')}</div>`;
 const pg=$('#pg',pv);
 const note=()=>{const k=sel.size;if(m==='delete')return k?`${k} to delete · ${n-k} kept`:'Click pages to mark them for deletion';
  if(m==='split'){try{const r=parseRanges(rg.value,n);return `${k} page${k===1?'':'s'} selected · ${r.length} PDF${r.length>1?'s':''} will be created`}catch(e){return `${k} selected`}}return `${k} of ${n} selected`};
 const upd=()=>{pg.querySelectorAll('.pt').forEach(el=>{const i=+el.dataset.i,on=sel.has(i);el.classList.toggle(m==='delete'?'del':'on',on);el.setAttribute('aria-pressed',on);
   if(m==='rotate'){const im=el.querySelector('img');if(im)im.dataset.r=on?(+$('#an').value||0):0}});
  if(m==='rotate')lazy(pg);$('#sc',pv).textContent=note()};
 const fromText=()=>{const s=safeSel(rg.value,n);if(s)sel=s;upd()};
 rg.addEventListener('input',fromText);if(m==='rotate')$('#an').addEventListener('change',upd);
 const tog=el=>{const i=+el.dataset.i;sel.has(i)?sel.delete(i):sel.add(i);rg.value=runs(sel);upd()};
 pg.onclick=e=>{const el=e.target.closest('.pt');if(el)tog(el)};pg.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){const el=e.target.closest('.pt');if(el){e.preventDefault();tog(el)}}};
 $('#sa',pv).onclick=()=>{sel=new Set([...Array(n).keys()]);rg.value=n>1?'1-'+n:'1';upd()};$('#sx',pv).onclick=()=>{sel=new Set();rg.value='';upd()};
 fromText();lazy(pg)}

/* one live page with text drawn on it (page numbers / watermark) */
function pageSample(c,draw){const {n,d,pv}=c;let cur=0,seq=0;const BC=new Map();
 pv.innerHTML=`<div class="pvnav"><button type="button" id="pp" aria-label="Previous page">‹</button><span id="pl"></span><button type="button" id="pnx" aria-label="Next page">›</button></div><div class="pvs"><canvas id="sc" aria-label="Page preview"></canvas></div><p class="note" style="text-align:center">Preview of the selected page. The same settings are applied to every page.</p>`;
 const cv=$('#sc',pv),render=async()=>{const my=++seq;$('#pl',pv).textContent=`Page ${cur+1} of ${n}`;let b=BC.get(cur);
  if(!b){b=await queue(async()=>{const p=await d.doc.getPage(cur+1),v=p.getViewport({scale:1});return{c:await pcanvas(d.doc,cur+1,560),pw:v.width}});BC.set(cur,b)}
  if(my!==seq)return;cv.width=b.c.width;cv.height=b.c.height;const x=cv.getContext('2d');x.drawImage(b.c,0,0);draw(x,b.c.width,b.c.height,cur,b.c.width/b.pw)};
 $('#pp',pv).onclick=()=>{if(cur>0){cur--;render()}};$('#pnx',pv).onclick=()=>{if(cur<n-1){cur++;render()}};
 $('#s2').querySelectorAll('input,select').forEach(e=>{e.addEventListener('input',render);e.addEventListener('change',render)});render()}

const PDFT={
'split-pdf':t=>pdfShell(t,{how:['Add one PDF.','Click pages or type ranges, like 1-3, 5, 8-10.','Each range becomes its own PDF; several results download as a ZIP.'],faq:['Can I split every page?','Yes: enter each page as its own range, for example 1, 2, 3.'],pv:'Page thumbnails',zm:1,s2:'Select pages',btn:'Split PDF',
  opts:n=>`<label>Pages to extract<input id="rg" value="1-${n}" placeholder="1-3, 5"></label><p class="note">Click page thumbnails on the right or type ranges. Each range becomes its own PDF.</p>`,init:c=>selInit(c,'split'),
  go:async(d,n,g)=>{const rs=parseRanges(g('rg').value,n),res=[];for(const [a,b] of rs){const o=await PDFLib.PDFDocument.create(),idx=[];for(let i=a-1;i<b;i++)idx.push(i);(await o.copyPages(d,idx)).forEach(p=>o.addPage(p));res.push([`pages-${a}${b>a?'-'+b:''}.pdf`,await checkPdf(await o.save(),idx.length)])}
   let h;if(res.length===1)h=mk(new Blob([res[0][1]],{type:'application/pdf'}),res[0][0]);else{const zip=new JSZip();res.forEach(r=>zip.file(r[0],r[1]));h=mk(await zip.generateAsync({type:'blob'}),'split-pages.zip')}
   return `<p class="ok">Created ${res.length} PDF${res.length>1?'s':''}.</p>${h}`}}),
'extract-pdf-pages':t=>pdfShell(t,{how:['Add a PDF.','Click the pages you want, or type ranges like 1-3, 5.','Download the new PDF.'],faq:['Can I pick several ranges?','Yes, separate them with commas.'],pv:'Page thumbnails',zm:1,s2:'Select pages to extract',btn:'Extract pages',
  opts:n=>rgI(n),init:c=>selInit(c,'extract'),
  pilot:pilot('extracted.pdf',n=>{const p=pgs($('#rg').value,n);return{k:p.length,send:{pages:runs(p)}}}),
  go:one('extracted.pdf',(d,n,g)=>sub(d,pgs(g('rg').value,n)))}),
'delete-pdf-pages':t=>pdfShell(t,{how:['Add a PDF.','Click the pages to delete, or type them.','Download the result.'],faq:['Is the original changed?','No. A new file is created.'],pv:'Page thumbnails',zm:1,s2:'Select pages to delete',btn:'Delete pages',
  opts:n=>`<label>Pages to delete<input id="rg" placeholder="2, 4-5"></label>`,init:c=>selInit(c,'delete'),
  pilot:pilot('trimmed.pdf',n=>{const p=pgs($('#rg').value,n);if(p.length===n)throw new Error('You cannot delete every page.');return{k:n-p.length,send:{pages:runs(p)}}}),
  go:one('trimmed.pdf',(d,n,g)=>{const x=new Set(pgs(g('rg').value,n)),k=[...Array(n).keys()].filter(i=>!x.has(i));if(!k.length)throw new Error('You cannot delete every page.');return sub(d,k)})}),
'rotate-pdf':t=>pdfShell(t,{how:['Add a PDF.','Choose pages and an angle; the previews rotate with your choice.','Download the rotated PDF.'],faq:['Is rotation clockwise?','Yes.'],pv:'Rotation preview',zm:1,s2:'Choose pages and angle',btn:'Rotate PDF',
  opts:n=>rgI(n)+'<label>Angle<select id="an"><option value="90">90° clockwise</option><option value="180">180°</option><option value="270">270°</option></select></label>',init:c=>selInit(c,'rotate'),
  pilot:pilot('rotated.pdf',n=>({k:n,send:{angle:+$('#an').value,pages:runs(pgs($('#rg').value,n))}})),
  go:one('rotated.pdf',(d,n,g)=>{pgs(g('rg').value,n).forEach(i=>{const p=d.getPage(i);p.setRotation(PDFLib.degrees((p.getRotation().angle+ +g('an').value)%360))});return d})}),
'add-page-numbers':t=>pdfShell(t,{how:['Add a PDF.','Choose position, size, start and format.','Download the numbered PDF.'],faq:['Which font is used?','Helvetica.'],pv:'Page preview',s2:'Choose numbering style',btn:'Add numbers',
  opts:n=>`<label>Position<select id="np"><option value="bottom-center">Bottom center</option><option value="bottom-right">Bottom right</option><option value="bottom-left">Bottom left</option><option value="top-center">Top center</option><option value="top-right">Top right</option></select></label><label>Font size<input id="ns" type="number" value="12" min="6" max="48"></label><label>Start at<input id="nst" type="number" value="1" min="0"></label><label>Format<select id="nf"><option value="1">1</option><option value="p">Page 1</option><option value="o">Page 1 of N</option></select></label>`,
  init:c=>pageSample(c,(x,W,H,i,sc)=>{const s=+$('#ns').value||12,st=parseInt($('#nst').value)||0,fm=$('#nf').value,[v,hz]=$('#np').value.split('-'),k=i+st,tx=fm==='1'?''+k:fm==='p'?'Page '+k:'Page '+k+' of '+(c.n+st-1);
   x.font=`${s*sc}px Helvetica,Arial,sans-serif`;x.fillStyle='#333';x.textBaseline='alphabetic';const tw=x.measureText(tx).width;x.fillText(tx,hz==='left'?36*sc:hz==='right'?W-36*sc-tw:(W-tw)/2,v==='top'?36*sc:H-30*sc)}),
  go:one('numbered.pdf',async(d,n,g)=>{const f=await d.embedFont(PDFLib.StandardFonts.Helvetica),s=+g('ns').value||12,st=parseInt(g('nst').value)||0,fm=g('nf').value,[v,hz]=g('np').value.split('-');d.getPages().forEach((p,i)=>{const{width:w,height:h}=p.getSize(),k=i+st,tx=fm==='1'?''+k:fm==='p'?'Page '+k:'Page '+k+' of '+(n+st-1),tw=f.widthOfTextAtSize(tx,s);p.drawText(tx,{x:hz==='left'?36:hz==='right'?w-36-tw:(w-tw)/2,y:v==='top'?h-36:30,size:s,font:f,color:PDFLib.rgb(.2,.2,.2)})});return d})}),
'pdf-watermark':t=>pdfShell(t,{how:['Add a PDF.','Enter the text and settings.','Download the watermarked PDF.'],faq:['Are all characters supported?','Only standard Latin characters. Image watermarks are not included yet.'],pv:'Watermark preview',s2:'Set up the watermark',btn:'Add watermark',
  opts:n=>`<label>Text<input id="wt" value="CONFIDENTIAL"></label><label>Size<input id="ws" type="number" value="60" min="10" max="200"></label><label>Opacity %<input id="wo" type="number" value="25" min="5" max="100"></label><label>Rotation °<input id="wr" type="number" value="45" min="0" max="360"></label>`,
  init:c=>pageSample(c,(x,W,H,i,sc)=>{const tx=$('#wt').value||'CONFIDENTIAL',z=(+$('#ws').value||60)*sc,rot=+$('#wr').value||0;x.save();x.globalAlpha=(+$('#wo').value||25)/100;x.fillStyle='#808080';x.font=`700 ${z}px Helvetica,Arial,sans-serif`;x.textBaseline='alphabetic';const w=x.measureText(tx).width;x.translate(W/2,H/2);x.rotate(-rot*Math.PI/180);x.fillText(tx,-w/2,z*.3);x.restore()}),
  go:one('watermarked.pdf',async(d,n,g)=>{const f=await d.embedFont(PDFLib.StandardFonts.HelveticaBold),x=g('wt').value||'CONFIDENTIAL',z=+g('ws').value||60,rot=+g('wr').value||0,th=rot*Math.PI/180;try{d.getPages().forEach(p=>{const{width:w,height:h}=p.getSize(),a=f.widthOfTextAtSize(x,z)/2,b=z*.3;p.drawText(x,{x:w/2-(a*Math.cos(th)-b*Math.sin(th)),y:h/2-(a*Math.sin(th)+b*Math.cos(th)),size:z,font:f,color:PDFLib.rgb(.5,.5,.5),opacity:(+g('wo').value||25)/100,rotate:PDFLib.degrees(rot)})})}catch(e){throw new Error('Use standard Latin characters in the watermark text.')}return d})})};
Object.assign(IMPL,PDFT);

/* ===== Merge PDF: Files / Pages views, thumbnails, zoom, drag reorder ===== */
const FCOL=['#F04438','#2F6BFF','#0E9F6E','#FFC21A','#8B4DF0','#FF8AB8'];
function merge(t){
 page(t,'<div id="z"></div>',['Add two or more PDFs.','Switch between Files and Pages to reorder (drag or use the arrows) and remove what you do not need.','Click Merge PDF, then download.'],['Does merging change my pages?','Pages are copied as they are. Forms and bookmarks from the original files may not carry over.']);
 let files=[],pages=[],view='f',FID=0;const z=$('#z');
 z.innerHTML=`<div class="mg"><div class="box" id="mbox">${sn(1,'Add &amp; arrange your PDFs')}<div id="dz"></div><input type="file" id="af" hidden multiple accept=".pdf,application/pdf">
  <div id="mbar" hidden><div class="mtb"><span class="seg" role="group" aria-label="View"><button type="button" id="vf" aria-pressed="true">Files</button><button type="button" id="vp" aria-pressed="false">Pages</button></span>${zmB}<span class="row" style="margin:0"><button type="button" id="ad">+ Add Files</button><button type="button" id="cl">Clear all</button></span></div></div><div id="mc" class="pvb"></div></div>
  <aside class="box mside">${sn(2,'Merge &amp; download')}<div class="stats" id="ms"></div><p class="note" id="mh">Add at least two PDFs to merge.</p><button class="pri big" id="go" data-t="Merge PDF" disabled>Merge PDF</button><div id="out" style="margin-top:12px"></div></aside></div>`;
 const mc=$('#mc'),order=()=>[...new Set(pages.map(p=>p.f))],fo=id=>files.find(f=>f.id===id);zoom($('#mbox'),mc);
 const addFiles=async fs=>{const p=fs.filter(isPdf);if(p.length<fs.length)toast('Only PDF files were added.');if(!p.length)return;toast('Reading '+p.length+' file'+(p.length>1?'s':'')+'…');
  for(const f of p){try{const ab=await buf(f);let lib;try{lib=await PDFLib.PDFDocument.load(ab)}catch(e){throw new Error(f.name+' could not be read. It may be corrupted or password-protected.')}
   const id=++FID,n=lib.getPageCount();let d=null;try{d=await openDoc(ab)}catch(e){}files.push({id,f,lib,d,n,col:FCOL[(id-1)%FCOL.length]});for(let i=0;i<n;i++)pages.push({f:id,i})}catch(e){toast(e.message)}}draw()};
 const imgT=(fl,i)=>fl.d?`<img data-d="${fl.d.id}" data-i="${i+1}" alt="" draggable="false">`:'<b class="pdfx">PDF</b>';
 const tb=(k,len)=>`<button type="button" class="rm" data-a="rm" data-k="${k}" aria-label="Remove">✕</button>`,mvb=(k,len)=>`<div class="tb"><button type="button" data-a="l" data-k="${k}" aria-label="Move earlier" ${k?'':'disabled'}>◀</button><button type="button" data-a="r" data-k="${k}" aria-label="Move later" ${k<len-1?'':'disabled'}>▶</button></div>`;
 const draw=()=>{cleanup();$('#out').innerHTML='';const ord=order(),has=pages.length>0;$('#dz').hidden=has;$('#mbar').hidden=!has;
  $('#ms').innerHTML=[['Files',ord.length],['Pages',pages.length],['Size',sz(ord.reduce((a,id)=>a+fo(id).f.size,0))]].map(a=>`<div class="stat"><b>${a[1]}</b><small>${a[0]}</small></div>`).join('');
  const ok=ord.length>=2;$('#go').disabled=!ok;$('#mh').textContent=ok?'Order is set in the Files and Pages views.':'Add at least two PDFs to merge.';
  $('#vf').setAttribute('aria-pressed',view==='f');$('#vp').setAttribute('aria-pressed',view==='p');
  if(!has){mc.innerHTML='';return}
  if(view==='f')mc.innerHTML=`<div class="pgrid">${ord.map((id,k)=>{const fl=fo(id),mine=pages.filter(p=>p.f===id);return `<div class="pt" data-k="${k}" style="--fc:${fl.col}"><div class="pi${fl.d?'':' ld'}">${imgT(fl,mine[0].i)}<span class="bd">${k+1}</span>${tb(k)}</div>${mvb(k,ord.length)}<span class="nm" title="${esc(fl.f.name)}">${esc(fl.f.name)}</span><span class="pn">${mine.length===fl.n?fl.n+' page'+(fl.n>1?'s':''):mine.length+' of '+fl.n+' pages'} · ${sz(fl.f.size)}</span></div>`}).join('')}</div>`;
  else mc.innerHTML=`<div class="pgrid">${pages.map((p,k)=>{const fl=fo(p.f);return `<div class="pt" data-k="${k}" style="--fc:${fl.col}"><div class="pi${fl.d?'':' ld'}">${imgT(fl,p.i)}<span class="bd">${k+1}</span>${tb(k)}</div>${mvb(k,pages.length)}<span class="pn">Page ${p.i+1}</span><span class="nm" title="${esc(fl.f.name)}">${esc(fl.f.name)}</span></div>`}).join('')}</div>`;
  lazy(mc);dnd(mc,view==='f'?mvF:mvP)};
 const mvP=(a,b)=>{const [x]=pages.splice(a,1);pages.splice(b,0,x);draw()};
 const mvF=(a,b)=>{const ord=order(),bl=ord.map(id=>pages.filter(p=>p.f===id)),[x]=bl.splice(a,1);bl.splice(b,0,x);pages=bl.flat();draw()};
 mc.onclick=e=>{const b=e.target.closest('[data-a]');if(!b)return;const k=+b.dataset.k,a=b.dataset.a;
  if(a==='l'||a==='r'){const to=a==='l'?k-1:k+1;(view==='f'?mvF:mvP)(k,to);return}
  if(view==='f'){const id=order()[k];pages=pages.filter(p=>p.f!==id);files=files.filter(f=>f.id!==id)}else{const id=pages[k].f;pages.splice(k,1);if(!pages.some(p=>p.f===id))files=files.filter(f=>f.id!==id)}draw()};
 $('#vf').onclick=()=>{view='f';draw()};$('#vp').onclick=()=>{view='p';draw()};
 $('#cl').onclick=()=>{if(confirm('Remove all files?')){files=[];pages=[];draw()}};
 const af=$('#af');$('#ad').onclick=()=>af.click();af.onchange=()=>{addFiles([...af.files]);af.value=''};
 dropzone($('#dz'),{accept:'.pdf,application/pdf',multiple:true,hint:'PDF files',onFiles:addFiles});
 const mb=$('#mbox');mb.addEventListener('dragover',e=>{if([...(e.dataTransfer?.types||[])].includes('Files'))e.preventDefault()});mb.addEventListener('drop',e=>{if(e.dataTransfer?.files?.length&&pages.length){e.preventDefault();addFiles([...e.dataTransfer.files])}});
 const go=$('#go');go.onclick=async()=>{const ord=order();if(ord.length<2)return toast('Add at least two PDFs.');busy(go,1);cleanup();$('#out').innerHTML='';
  try{const o=await PDFLib.PDFDocument.create();let i=0;while(i<pages.length){const p=pages[i],idx=[p.i];let j=i;while(j+1<pages.length&&pages[j+1].f===p.f){j++;idx.push(pages[j].i)}(await o.copyPages(fo(p.f).lib,idx)).forEach(x=>o.addPage(x));i=j+1}
   const b=await pdfBlob(await o.save(),pages.length);$('#out').innerHTML=`<p class="ok">Merged ${ord.length} files into ${o.getPageCount()} pages.</p>${mk(b,'merged.pdf')}`}
  catch(e){$('#out').innerHTML=`<p class="er">${esc(e.message)}</p>`}busy(go,0);go.disabled=order().length<2};
 draw()}

/* ===== JPG to PDF: pages preview with order ===== */
function jpg2pdf(t){page(t,'<div id="z"></div>',['Add JPG, PNG or WebP images.','Drag the page previews (or use the arrows) to set the order, then choose page size and margin.','Create the PDF and download it.'],['Which size should I pick?','A4 or Letter place each image on a standard page. Fit to image makes each page match its image.']);
 let it=[];const z=$('#z');
 z.innerHTML=`<div class="sm"><div>${bx(1,'Upload images','<div id="dz"></div>')}${bx(2,'Page settings',`<div class="row"><label>Page size<select id="ps"><option value="a4">A4</option><option value="letter">Letter</option><option value="fit">Fit to image</option></select></label><label>Orientation<select id="or"><option value="p">Portrait</option><option value="l">Landscape</option></select></label><label>Margin<select id="mg"><option value="0">None</option><option value="10" selected>10 mm</option><option value="20">20 mm</option></select></label></div>`)}${bx(3,'Create PDF',`<div class="row"><button class="pri" id="go" data-t="Create PDF" disabled>Create PDF</button><button id="cl">Remove all</button></div><div id="out"></div>`)}</div>
  <div>${bx(0,'',`<div class="pvh"><span>Page previews &amp; order</span>${zmB}</div><div id="pvb" class="pvb"></div>`)}</div></div>`;
 const pvb=$('#pvb');zoom(pvb.parentNode,pvb);
 const mv=(a,b)=>{const [x]=it.splice(a,1);it.splice(b,0,x);draw()};
 const draw=()=>{const ps=$('#ps').value,L=$('#or').value==='l',m=$('#mg').value*2.835;$('#go').disabled=!it.length;
  if(!it.length){pvb.innerHTML='<div class="pv"><p>Add images to see your pages here.</p></div>';return}
  pvb.innerHTML=`<div class="pgrid">${it.map((x,i)=>{let W,H;if(ps==='fit'){W=x.w+2*m;H=x.h+2*m}else{[W,H]=ps==='a4'?[595.28,841.89]:[612,792];if(L)[W,H]=[H,W]}const px=m/W*100,py=m/H*100;
   return `<div class="pt im" data-k="${i}"><div class="pi ld" style="aspect-ratio:${W}/${H}"><img alt="" draggable="false" src="${x.u}" style="left:${px}%;top:${py}%;width:${100-2*px}%;height:${100-2*py}%"><span class="bd">${i+1}</span><button type="button" class="rm" data-a="rm" data-k="${i}" aria-label="Remove ${esc(x.f.name)}">✕</button></div><div class="tb"><button type="button" data-a="l" data-k="${i}" aria-label="Move earlier" ${i?'':'disabled'}>◀</button><button type="button" data-a="r" data-k="${i}" aria-label="Move later" ${i<it.length-1?'':'disabled'}>▶</button></div><span class="nm" title="${esc(x.f.name)}">${esc(x.f.name)}</span></div>`}).join('')}</div>`;dnd(pvb,mv)};
 pvb.onclick=e=>{const b=e.target.closest('[data-a]');if(!b)return;const k=+b.dataset.k,a=b.dataset.a;if(a==='rm'){URL.revokeObjectURL(it[k].u);it.splice(k,1);draw()}else mv(k,a==='l'?k-1:k+1)};
 ['ps','or','mg'].forEach(id=>$('#'+id).onchange=draw);
 $('#cl').onclick=()=>{it.forEach(x=>URL.revokeObjectURL(x.u));it=[];$('#out').innerHTML='';draw()};
 dropzone($('#dz'),{accept:'image/jpeg,image/png,image/webp',multiple:true,hint:'JPG, PNG or WebP',onFiles:async n=>{n=n.filter(f=>/^image\/(jpeg|png|webp)$/.test(f.type));for(const f of n){try{const im=await readImg(f);it.push({f,w:im.naturalWidth,h:im.naturalHeight,u:URL.createObjectURL(f)})}catch(e){toast(f.name+': '+e.message)}}draw()}});
 const go=$('#go');go.onclick=async()=>{busy(go,1);cleanup();try{const o=await PDFLib.PDFDocument.create(),ps=$('#ps').value,L=$('#or').value==='l',m=$('#mg').value*2.835;
   for(const {f} of it){const img=await pdfImage(o,f);
    let W,H;if(ps==='fit'){W=img.width+2*m;H=img.height+2*m}else{[W,H]=ps==='a4'?[595.28,841.89]:[612,792];if(L)[W,H]=[H,W]}
    const s=Math.min((W-2*m)/img.width,(H-2*m)/img.height,ps==='fit'?1:Infinity),w=img.width*s,h=img.height*s;o.addPage([W,H]).drawImage(img,{x:(W-w)/2,y:(H-h)/2,width:w,height:h})}
   const b=await pdfBlob(await o.save(),it.length);$('#out').innerHTML=`<p class="ok">Created a ${o.getPageCount()}-page PDF.</p>${mk(b,'images.pdf')}`}catch(e){$('#out').innerHTML=`<p class="er">${esc(e.message)}</p>`}busy(go,0);go.disabled=!it.length};draw()}

/* ===== Image Compressor / Resizer: live before-after ===== */
function imgTool(t){const mode=t.id,cmp=mode==='image-compressor';
 page(t,'<div id="z"></div>',['Add a JPG, PNG or WebP image.',cmp?'Set the quality; the preview updates as you move the slider.':'Enter a size or choose a preset; the preview updates live.','Check the result and download it.'],['Will quality change?','Lower quality means smaller files with visible loss at the extreme. Compare before and after in the preview. PNG files are re-encoded as JPEG when compressing.']);
 const z=$('#z');let ou=null,ru=null,last=null,seq=0;
 const pick=()=>{if(ou)URL.revokeObjectURL(ou);if(ru)URL.revokeObjectURL(ru);ou=ru=last=null;z.innerHTML=`<div class="sm"><div>${bx(1,'Upload image','<div id="dz"></div>')}</div><div>${bx(0,'',`<div class="pvh"><span>Before &amp; after</span></div><div class="pv"><p>Upload an image to see the before and after previews.</p></div>`)}</div></div>`;
  dropzone($('#dz'),{accept:'image/jpeg,image/png,image/webp',multiple:false,hint:'JPG, PNG or WebP',onFiles:async([f])=>{if(!/^image\/(jpeg|png|webp)$/.test(f.type))return toast('Unsupported file. Use JPG, PNG or WebP.');let im;try{im=await readImg(f)}catch(e){return toast(e.message)}setup(f,im)}})};
 const setup=(f,im)=>{const W=im.naturalWidth,H=im.naturalHeight;ou=URL.createObjectURL(f);
  const opts=cmp?`<label style="flex:1;min-width:200px"><span>Quality: <span id="qv">70</span>%</span><input id="ql" type="range" min="10" max="95" value="70"></label>`:`<label>Width (px)<input id="w" type="number" min="1" max="8000" value="${W}"></label><label>Height (px)<input id="h" type="number" min="1" max="8000" value="${H}"></label><label>Preset<select id="ps"><option value="">Custom</option><option value="1920">1920 wide</option><option value="1280">1280 wide</option><option value="800">800 wide</option><option value="512">512 wide</option></select></label><label style="flex-direction:row;align-items:center;gap:8px"><input id="ar" type="checkbox" checked>Keep proportions</label>`;
  z.innerHTML=`<div class="sm"><div>${bx(1,'Upload image',`<div class="file"><span class="n">${esc(f.name)}</span><small>${W}×${H} · ${sz(f.size)}</small></div><div class="row"><button id="rs">Change image</button></div>`)}${bx(2,cmp?'Set quality':'Choose size',`<div class="row">${opts}</div>${cmp&&f.type==='image/png'?'<p class="note">PNG is re-encoded as JPEG to make it smaller.</p>':''}`)}${bx(3,'Download',`<div class="row"><button class="pri" id="go" disabled>Download image</button></div>`)}</div>
   <div>${bx(0,'',`<div class="pvh"><span>Before &amp; after</span></div><div class="cmp"><div><span class="lab">Original</span><div class="imgbox"><img alt="Original image" src="${ou}"></div><div class="cap">${W}×${H} · ${sz(f.size)}</div></div><div><span class="lab">${cmp?'Compressed':'Resized'}</span><div class="imgbox" id="ia"><p class="note">Processing…</p></div><div class="cap" id="ic"></div></div></div><div id="msg"></div>`)}</div></div>`;
  $('#rs').onclick=pick;
  const upd=async()=>{const my=++seq;try{let w=W,h=H,type=f.type,q=.92;if(cmp){q=$('#ql').value/100;if(type==='image/png')type='image/jpeg'}else{w=Math.round($('#w').value);h=Math.round($('#h').value);if(!(w>0&&h>0&&w<=8000&&h<=8000))throw new Error('Enter a width and height between 1 and 8000.')}
    const b=await enc(im,w,h,type,q);if(my!==seq)return;if(!b)throw new Error('This browser could not create '+EXT[type]+' files.');
    if(ru)URL.revokeObjectURL(ru);ru=URL.createObjectURL(b);const d=(1-b.size/f.size)*100;
    $('#ia').innerHTML=`<img alt="${cmp?'Compressed':'Resized'} image" src="${ru}" ${cmp?'':`style="width:${Math.min(100,w/W*100)}%;margin:0 auto"`}>`;
    $('#ic').innerHTML=`${w}×${h} · ${sz(b.size)} · <b class="${d>0?'ok':'er'}">${d>0?d.toFixed(0)+'% smaller':Math.abs(d).toFixed(0)+'% larger'}</b>`;$('#msg').innerHTML='';
    last={b,name:f.name.replace(/\.[^.]+$/,'')+'-'+mode.split('-')[1]+'.'+EXT[type]};$('#go').disabled=false}
   catch(e){if(my!==seq)return;last=null;$('#go').disabled=true;$('#msg').innerHTML=`<p class="er">${esc(e.message)}</p>`}};
  const du=debounce(upd,180);
  if(cmp)$('#ql').oninput=e=>{$('#qv').textContent=e.target.value;du()};
  else{const w=$('#w'),h=$('#h');w.oninput=()=>{if($('#ar').checked)h.value=Math.round(w.value*H/W);$('#ps').value='';du()};h.oninput=()=>{if($('#ar').checked)w.value=Math.round(h.value*W/H);$('#ps').value='';du()};
   $('#ps').onchange=e=>{if(e.target.value){w.value=e.target.value;h.value=Math.round(w.value*H/W);du()}};$('#ar').onchange=()=>{if($('#ar').checked){h.value=Math.round(w.value*H/W);du()}}}
  $('#go').onclick=()=>{if(!last)return;const u=URL.createObjectURL(last.b),a=document.createElement('a');a.href=u;a.download=last.name;a.click();setTimeout(()=>URL.revokeObjectURL(u),4000);toast('Downloaded ('+sz(last.b.size)+')')};upd()};
 pick()}

/* ===== Image Converter: original vs converted preview ===== */
async function converter(t){
 const all=[['png','PNG'],['jpg','JPG'],['webp','WebP'],['avif','AVIF'],['bmp','BMP'],['ico','ICO']],ok={webp:await canEnc('image/webp'),avif:await canEnc('image/avif')},outs=all.filter(o=>ok[o[0]]!==false);
 page(t,`<details class="fmt"><summary>Supported formats</summary><p><b>Open:</b> JPG, PNG, WebP, GIF (first frame), BMP, SVG, AVIF and ICO, depending on your browser.</p><p><b>Save as:</b> ${outs.map(o=>o[1]).join(', ')}. ${ok.avif?'':'AVIF saving is not available in this browser. '}ICO files are saved at up to 256 px. JPG and BMP have no transparency, so transparent areas become white.</p><p><b>Not supported yet:</b> TIFF, HEIC/HEIF, RAW, PSD, TGA, DDS, JPEG 2000, JPEG XL, PNM, APNG animation and GIF output. They need decoders this version does not include.</p></details><div id="z"></div>`,[],['Which formats can I use?','Anything your browser can open can be converted to the formats in the list. Open the format details above for the full picture.']);
 let fs=[],tu=[],sel=0,fmv=outs[0][0],qv=90,pu=[],seq=0;const z=$('#z'),ims=new WeakMap(),gi=async f=>{if(!ims.has(f))ims.set(f,await readImg(f));return ims.get(f)};
 const pv=async()=>{const box=$('#cp');if(!box||!fs.length)return;const f=fs[sel],my=++seq;pu.forEach(URL.revokeObjectURL);pu=[];const ou=URL.createObjectURL(f);pu.push(ou);
  box.innerHTML=`<div class="cmp"><div><span class="lab">Original</span><div class="imgbox"><img alt="Original image" src="${ou}"></div><div class="cap">${esc(f.name)} · ${sz(f.size)}</div></div><div><span class="lab">Converted · ${fmv.toUpperCase()}</span><div class="imgbox" id="cvb"><p class="note">Converting…</p></div><div class="cap" id="cvc"></div></div></div>`;
  try{const b=await encImg(await gi(f),fmv,qv/100);if(my!==seq)return;const u=URL.createObjectURL(b);pu.push(u);$('#cvb').innerHTML=`<img alt="Converted image" src="${u}">`;const d=(1-b.size/f.size)*100;$('#cvc').innerHTML=`${sz(b.size)} · <b class="${d>0?'ok':'er'}">${d>0?d.toFixed(0)+'% smaller':Math.abs(d).toFixed(0)+'% larger'}</b>`}
  catch(e){if(my!==seq)return;$('#cvb').innerHTML=`<p class="er">${esc(/\.(tiff?|heic|heif|psd|tga|dds|jp2|jxl|pnm|pbm|pgm|ppm|cr2|nef|arw|dng)$/i.test(f.name)?'This format needs a decoder that is not included yet.':(e.message||'This image could not be converted.'))}</p>`}};
 const dpv=debounce(pv,200);
 const draw=()=>{tu.forEach(URL.revokeObjectURL);tu=fs.map(f=>URL.createObjectURL(f));if(sel>=fs.length)sel=Math.max(0,fs.length-1);
  z.innerHTML=`<div class="sm"><div>${bx(1,'Upload images','<div id="dz"></div>'+fs.map((f,i)=>`<div class="file fsel${i===sel?' act':''}" data-s="${i}" tabindex="0" role="button" aria-pressed="${i===sel}" title="Show preview"><img alt="" src="${tu[i]}" style="width:44px;height:44px;object-fit:cover;border-radius:8px"><span class="n">${esc(f.name)}</span><small>${sz(f.size)}</small><button data-r="${i}" aria-label="Remove ${esc(f.name)}">✕</button></div>`).join(''))}
   ${fs.length?bx(2,'Choose format',`<div class="row"><label>Convert to<select id="fm">${outs.map(o=>`<option value="${o[0]}"${o[0]===fmv?' selected':''}>${o[1]}</option>`).join('')}</select></label><label><span>Quality: <span id="qv">${qv}</span>% (JPG, WebP, AVIF)</span><input id="ql" type="range" min="40" max="100" value="${qv}"></label></div>`)+bx(3,'Convert &amp; download',`<div class="row"><button class="pri" id="go" data-t="Convert">Convert</button><button id="cl">Remove all</button></div><div id="res"></div>`):''}</div>
   <div>${bx(0,'',`<div class="pvh"><span>Preview</span></div><div id="cp">${fs.length?'':'<div class="pv"><p>Upload an image to see the original and converted previews.</p></div>'}</div>`)}</div></div>`;
  dropzone($('#dz'),{accept:'image/*,.bmp,.ico,.avif,.svg,.tif,.tiff,.heic,.heif',multiple:true,hint:'JPG, PNG, WebP, GIF, BMP, SVG, AVIF, ICO',onFiles:n=>{fs=fs.concat(n);if(fs.length===n.length)sel=0;draw()}});
  z.querySelectorAll('[data-s]').forEach(el=>{const pickIt=()=>{sel=+el.dataset.s;z.querySelectorAll('[data-s]').forEach(x=>{const a=x===el;x.classList.toggle('act',a);x.setAttribute('aria-pressed',a)});pv()};el.onclick=e=>{if(!e.target.closest('[data-r]'))pickIt()};el.onkeydown=e=>{if(e.target===el&&(e.key==='Enter'||e.key===' ')){e.preventDefault();pickIt()}}});
  z.querySelectorAll('[data-r]').forEach(b=>b.onclick=()=>{fs.splice(+b.dataset.r,1);if(sel>=+b.dataset.r&&sel>0)sel--;draw()});
  if(!fs.length)return;
  $('#cl').onclick=()=>{fs=[];cleanup();draw()};$('#fm').onchange=e=>{fmv=e.target.value;pv()};$('#ql').oninput=e=>{qv=+e.target.value;$('#qv').textContent=qv;dpv()};
  const go=$('#go');go.onclick=async()=>{busy(go,1);cleanup();const f=fmv,q=qv/100,res=[];let h='';
   for(const file of fs){try{const im=await gi(file),b=await encImg(im,f,q),nm=file.name.replace(/\.[^.]+$/,'')+'.'+f,u=URL.createObjectURL(b);urls.push(u);res.push([nm,b]);
     h+=`<div class="file"><img alt="Converted ${esc(nm)}" src="${u}" style="width:56px;height:56px;object-fit:cover;border-radius:8px"><span class="n">${esc(nm)}</span><small>${sz(file.size)} → ${sz(b.size)}</small><a class="btn pri" href="${u}" download="${esc(nm)}">Download</a></div>`}
    catch(e){const x=/\.(tiff?|heic|heif|psd|tga|dds|jp2|jxl|pnm|pbm|pgm|ppm|cr2|nef|arw|dng)$/i.test(file.name);h+=`<div class="file"><span class="n er">${esc(file.name)}: ${x?'this format needs a decoder that is not included yet.':esc(e.message||'could not be opened.')}</span></div>`}}
   if(res.length>1){const zp=new JSZip();const cnt={};res.forEach(([n,bl])=>{const c=cnt[n]=(cnt[n]||0)+1,k=n.lastIndexOf('.');zp.file(c>1?n.slice(0,k)+'-'+c+n.slice(k):n,bl)});h+=`<div class="row">${mk(await zp.generateAsync({type:'blob'}),'converted-images.zip')}</div>`}
   $('#res').innerHTML=`${res.length?`<p class="ok">Converted ${res.length} of ${fs.length} image${fs.length>1?'s':''}.</p>`:'<p class="er">Nothing could be converted.</p>'}${h}`;busy(go,0)};
  pv()};draw()}

/* ===== Image Color Picker: image + selected point ===== */
function picker(t){page(t,'<div id="z"></div>',['Add an image.','Click any pixel.','Copy the HEX, RGB or HSL value.'],['How accurate is it?','It reads the exact pixel you click from the decoded image.']);const z=$('#z');
 const pick=()=>{z.innerHTML=`<div class="sm"><div>${bx(0,'Upload image','<div id="dz"></div>')}</div><div>${bx(0,'',`<div class="pvh"><span>Image</span></div><div class="pv"><p>Upload an image, then click it to pick a color.</p></div>`)}</div></div>`;
  dropzone($('#dz'),{accept:'image/*',multiple:false,hint:'JPG, PNG or WebP',onFiles:async([f])=>{let im;try{im=await readImg(f)}catch(e){return toast(e.message)}
   z.innerHTML=`<div class="sm"><div>${bx(0,'Image',`<div class="file"><span class="n">${esc(f.name)}</span><small>${im.naturalWidth}×${im.naturalHeight}</small></div><div class="row"><button id="rs">Change image</button></div>`)}${bx(0,'Selected color',`<div id="sw"><p class="note">Click anywhere on the image to pick a color.</p></div>`)}</div>
    <div>${bx(0,'',`<div class="pvh"><span>Click the image to pick a color</span></div><div class="pickw" id="pw"><canvas id="cv"></canvas><span class="mkr" id="mk" hidden></span></div><div id="pc" class="note" aria-live="polite"></div>`)}</div></div>`;
   $('#rs').onclick=pick;const c=$('#cv'),mk_=$('#mk');c.width=im.naturalWidth;c.height=im.naturalHeight;const x=c.getContext('2d',{willReadFrequently:true});x.drawImage(im,0,0);
   c.onclick=e=>{const r=c.getBoundingClientRect(),px=Math.min(c.width-1,Math.max(0,Math.floor((e.clientX-r.left)*c.width/r.width))),py=Math.min(c.height-1,Math.max(0,Math.floor((e.clientY-r.top)*c.height/r.height))),[R,G,B]=x.getImageData(px,py,1,1).data,hex='#'+[R,G,B].map(v=>v.toString(16).padStart(2,'0')).join('').toUpperCase();
    const r1=R/255,g1=G/255,b1=B/255,mx=Math.max(r1,g1,b1),mn=Math.min(r1,g1,b1),l=(mx+mn)/2,dl=mx-mn;let h=0,s=0;if(dl){s=dl/(1-Math.abs(2*l-1));h=mx===r1?((g1-b1)/dl)%6:mx===g1?(b1-r1)/dl+2:(r1-g1)/dl+4;h=Math.round((h*60+360)%360)}
    const v=[hex,`rgb(${R}, ${G}, ${B})`,`hsl(${h}, ${Math.round(s*100)}%, ${Math.round(l*100)}%)`];
    mk_.hidden=false;mk_.style.left=((e.clientX-r.left)/r.width*100)+'%';mk_.style.top=((e.clientY-r.top)/r.height*100)+'%';
    $('#sw').innerHTML=`<div class="row"><div style="width:64px;height:64px;border-radius:12px;border:1px solid var(--bd);background:${hex}"></div><div><b style="font-size:20px">${hex}</b><div class="note" style="margin:0">Pixel ${px}, ${py}</div></div></div><div class="row">${v.map(q=>`<button data-cp="${q}">${q}</button>`).join('')}</div>`;
    $('#pc').innerHTML=`<span class="dot" style="background:${hex}"></span> <b>${hex}</b> · ${v[1]} · ${v[2]}`}}})};pick()}

/* ===== Base64 to Image: decoded preview ===== */
function fromB64(t){page(t,'<div id="z"></div>',['Paste Base64 data (with or without the data:image prefix).','The image decodes and previews on the right.','Download the image.'],['Which format is assumed?','Without a prefix, PNG is assumed.']);const z=$('#z');
 z.innerHTML=`<div class="sm"><div>${bx(0,'Base64 or data URL',`<textarea id="i" spellcheck="false" aria-label="Base64 data" placeholder="Paste Base64 data here…"></textarea><div class="row"><button class="pri" id="go">Decode image</button><button id="cl">Clear</button></div><div id="out"></div>`)}</div><div>${bx(0,'',`<div class="pvh"><span>Decoded image</span></div><div id="pb"><div class="pv"><p>Paste Base64 data to see the decoded image.</p></div></div>`)}</div></div>`;
 let seq=0;const decode=async(quiet)=>{let s=$('#i').value.trim();const my=++seq;cleanup();$('#out').innerHTML='';if(!s){$('#pb').innerHTML='<div class="pv"><p>Paste Base64 data to see the decoded image.</p></div>';if(!quiet)toast('Paste Base64 data first.');return}
  if(!s.startsWith('data:'))s='data:image/png;base64,'+s.replace(/\s/g,'');
  try{const im=await new Promise((r,j)=>{const m=new Image();m.onload=()=>r(m);m.onerror=()=>j(new Error('This is not valid image Base64 data.'));m.src=s});if(my!==seq)return;const mime=s.slice(5,s.indexOf(';')),b=new Blob([Uint8Array.from(atob(s.slice(s.indexOf(',')+1)),c=>c.charCodeAt(0))],{type:mime});
   $('#pb').innerHTML=`<div class="pv"><img alt="Decoded image" style="max-width:100%;max-height:420px;border-radius:10px" src="${s}"></div><p class="ok" style="margin:10px 0 0">${im.naturalWidth}×${im.naturalHeight} · ${sz(b.size)}</p>`;$('#out').innerHTML=`<div class="row">${mk(b,'decoded.'+(EXT[mime]||'png'))}</div>`}
  catch(e){if(my!==seq)return;$('#pb').innerHTML=`<div class="pv"><p class="er">${esc(e.message)}</p></div>`}};
 $('#go').onclick=()=>decode(false);$('#i').addEventListener('input',debounce(()=>{if($('#i').value.trim().length>20||!$('#i').value.trim())decode(true)},450));
 $('#cl').onclick=()=>{$('#i').value='';decode(true)}}

function wmark(t){page(t,'<div id="z"></div>',['Add the image you want to protect.','Choose text or a logo, then adjust size, opacity, rotation and position.','Check the live preview, create the image and download it.'],['Does the original change?','No. You download a new file and your original stays untouched.']);
 const z=$('#z');
 const pick=()=>{z.innerHTML=`<div class="sm"><div>${bx(1,'Upload image','<div id="dz"></div>')}</div><div>${bx(0,'',`<div class="pvh"><span>Live preview</span></div><div class="pv"><p>Upload an image to preview your watermark.</p></div>`)}</div></div>`;
  dropzone($('#dz'),{accept:'image/jpeg,image/png,image/webp',multiple:false,hint:'JPG, PNG or WebP',onFiles:async([f])=>{let im;try{im=await readImg(f)}catch(e){return toast(e.message)}start(f,im)}})};
 const start=(f,im)=>{const W=im.naturalWidth,H=im.naturalHeight;let wi=null;
  z.innerHTML=`<div class="sm"><div>${bx(1,'Upload image',`<div class="file"><span class="n">${esc(f.name)}</span><small>${W}×${H} · ${sz(f.size)}</small></div><div class="row"><button id="rs">Change image</button></div>`)}
  ${bx(2,'Design your watermark',`<div class="row"><label>Type<select id="md"><option value="t">Text</option><option value="i">Image (logo)</option></select></label></div><div class="row" id="tr"><label>Text<input id="tx" value="© ToolNest"></label><label>Color<input id="co" type="color" value="#ffffff"></label></div><div class="row" id="ir" hidden><label>Logo image<input id="wf" type="file" accept="image/png,image/jpeg,image/webp"></label></div><div class="row"><label><span>Size: <span id="szv">20</span>%</span><input id="sz" type="range" min="3" max="80" value="20"></label><label><span>Opacity: <span id="opv">50</span>%</span><input id="op" type="range" min="5" max="100" value="50"></label><label><span>Rotation: <span id="rov">0</span>°</span><input id="ro" type="range" min="-180" max="180" value="0"></label></div><div class="row"><label>Position<select id="po"><option value="tl">Top left</option><option value="tc">Top center</option><option value="tr">Top right</option><option value="ml">Middle left</option><option value="mc">Center</option><option value="mr">Middle right</option><option value="bl">Bottom left</option><option value="bc">Bottom center</option><option value="br" selected>Bottom right</option></select></label><label>Repeat across image<input id="ti" type="checkbox"></label><label><span>Spacing: <span id="gpv">30</span>%</span><input id="gp" type="range" min="0" max="200" value="30"></label></div>`)}
  ${bx(3,'Create &amp; download',`<div class="row"><label>Format<select id="fm"><option value="image/png">PNG</option><option value="image/jpeg">JPG</option><option value="image/webp">WebP</option></select></label></div><div class="row"><button class="pri" id="go" data-t="Create image">Create image</button></div><div id="out"></div>`)}</div>
  <div>${bx(0,'',`<div class="pvh"><span>Live preview</span></div><div class="pvs"><canvas id="cv"></canvas></div>`)}</div></div>`;
  const c=$('#cv'),x=c.getContext('2d');c.width=W;c.height=H;
  const draw=()=>{x.clearRect(0,0,W,H);x.drawImage(im,0,0);const op=$('#op').value/100,ro=$('#ro').value*Math.PI/180,s=$('#sz').value/100,T_=$('#md').value==='t',txt=$('#tx').value;let ww,wh,fs=Math.max(8,Math.round(W*s/5));
   if(T_){if(!txt)return;x.font=`700 ${fs}px Inter,Arial,sans-serif`;ww=x.measureText(txt).width;wh=fs}else{if(!wi)return;ww=W*s;wh=ww*wi.naturalHeight/wi.naturalWidth}
   const st=(cx,cy)=>{x.save();x.globalAlpha=op;x.translate(cx,cy);x.rotate(ro);if(T_){x.font=`700 ${fs}px Inter,Arial,sans-serif`;x.fillStyle=$('#co').value;x.textAlign='center';x.textBaseline='middle';x.fillText(txt,0,0)}else x.drawImage(wi,-ww/2,-wh/2,ww,wh);x.restore()};
   if($('#ti').checked){const g=$('#gp').value/100,sx=ww*(1+g),sy=wh*(1+g*1.5);let n=0;for(let yy=0,r=0;yy<H+sy&&n<3000;yy+=sy,r++)for(let xx=(r%2?-sx/2:0);xx<W+sx&&n<3000;xx+=sx,n++)st(xx,yy)}
   else{const m=Math.min(W,H)*.04,p=$('#po').value,cx=p[1]==='l'?m+ww/2:p[1]==='r'?W-m-ww/2:W/2,cy=p[0]==='t'?m+wh/2:p[0]==='b'?H-m-wh/2:H/2;st(cx,cy)}};
  ['sz','op','ro','gp'].forEach(k=>$('#'+k).addEventListener('input',()=>{$('#'+k+'v').textContent=$('#'+k).value}));
  z.querySelectorAll('input,select').forEach(e=>{if(e.id!=='wf')e.addEventListener('input',draw);e.addEventListener('change',draw)});
  $('#md').addEventListener('change',()=>{const i=$('#md').value==='i';$('#tr').hidden=i;$('#ir').hidden=!i;draw()});
  $('#wf').onchange=async e=>{const g=e.target.files[0];if(!g)return;try{wi=await readImg(g);draw()}catch(er){toast('The logo could not be read.')}};
  $('#rs').onclick=pick;draw();
  const go=$('#go');go.onclick=async()=>{busy(go,1);cleanup();try{if($('#md').value==='i'&&!wi)throw new Error('Choose a logo image first.');if($('#md').value==='t'&&!$('#tx').value)throw new Error('Enter the watermark text.');const ty=$('#fm').value;let src=c;if(ty==='image/jpeg'){src=document.createElement('canvas');src.width=W;src.height=H;const q=src.getContext('2d');q.fillStyle='#fff';q.fillRect(0,0,W,H);q.drawImage(c,0,0)}
   const b=await new Promise(r=>src.toBlob(r,ty,.95));if(!b||b.type!==ty)throw new Error('This browser cannot create that format. Try PNG or JPG.');$('#out').innerHTML=`<p class="ok">Watermark added · ${sz(b.size)}</p><div class="row">${mk(b,f.name.replace(/\.[^.]+$/,'')+'-watermarked.'+EXT[ty])}</div>`}catch(e){$('#out').innerHTML=`<p class="er">${esc(e.message)}</p>`}busy(go,0)}};
 pick()}

/* ===== homepage: rotating category heading ===== */
const HR=[['PDF Tools','pdf'],['Image Tools','image'],['Text Tools','text'],['Developer Tools','dev'],['Productivity Tools','prod'],['Calculator Tools','calc']];
function rotHero(){const r=$('#rot');if(!r)return;const w=[...r.children];let i=0,hov=false;
 const on=()=>hov=true,off=()=>hov=false;r.addEventListener('mouseenter',on);r.addEventListener('mouseleave',off);r.addEventListener('focusin',on);r.addEventListener('focusout',off);
 const tm=setInterval(()=>{if(!document.body.contains(r)){clearInterval(tm);return}if(hov||document.hidden)return;const c=w[i];i=(i+1)%w.length;const n=w[i];
  c.classList.remove('on');c.classList.add('out');c.tabIndex=-1;c.setAttribute('aria-hidden','true');n.classList.remove('out');n.classList.add('on');n.tabIndex=0;n.removeAttribute('aria-hidden');setTimeout(()=>c.classList.remove('out'),650)},2000)}

const ldjs=(u,g)=>window[g]?Promise.resolve():loadJs(u);
const OLG=[['eng+hin','English + Hindi (eng+hin)'],['eng','English'],['hin','Hindi'],['spa','Spanish'],['fra','French'],['deu','German']];
function ocr(t){page(t,'<div id="z"></div>',['Add an image that contains text.','The text is extracted automatically. Change the language and extract again if needed.','Edit the result, then copy or download it.'],['Why is the first run slower?','The OCR engine and language data download once and are then cached by your browser. Recognition itself runs on your device.']);
 const z=$('#z');
 const pick=()=>{dropzone(z,{accept:'image/png,image/jpeg,image/webp,image/bmp',multiple:false,hint:'JPG, PNG, WebP or BMP',onFiles:([f])=>{if(!/^image\/(png|jpeg|webp|bmp)$/.test(f.type))return toast('Please choose a JPG, PNG, WebP or BMP image.');start(f)}});z.insertAdjacentHTML('afterbegin','<div class="sn"><i>1</i>Upload image</div>')};
 async function start(f){let im;try{im=await readImg(f)}catch(e){return toast(e.message)}const u=URL.createObjectURL(f);urls.push(u);
  z.innerHTML=`<div class="panel"><div class="sn"><i>1</i>Upload image</div><div class="file"><span class="n">${esc(f.name)}</span><small>${im.naturalWidth}×${im.naturalHeight} · ${sz(f.size)}</small></div><div class="sn" style="margin-top:18px"><i>2</i>Choose language</div><label class="lab" for="olang">OCR Language</label><select id="olang">${OLG.map(o=>`<option value="${o[0]}">${o[1]}</option>`).join('')}</select>
  <div class="sn" style="margin-top:18px"><i>3</i>Review the extracted text</div>
  <div class="two"><div><div class="lab">Uploaded image</div><div class="imgbox"><img alt="Uploaded image" src="${u}"></div></div><div><div class="lab">Extracted text (editable)</div><textarea id="ot" class="otx" placeholder="Extracted text will appear here…" aria-label="Extracted text" readonly></textarea></div></div>
  <div class="bar" role="progressbar" aria-valuemin="0" aria-valuemax="100"><i id="bf" style="width:0"></i></div><div id="pg" class="note" aria-live="polite"></div>
  <div class="sn" style="margin-top:14px"><i>4</i>Copy or download</div><div class="row"><button class="pri" id="go" data-t="Extract text">Extract text</button><button id="cp">Copy Text</button><button id="dl">Download TXT</button><button id="rs">Choose another image</button></div><div id="oe"></div></div>`;
  const go=$('#go'),ot=$('#ot'),bf=$('#bf'),pg=$('#pg');
  $('#cp').onclick=()=>ot.value?CP(ot.value):toast('There is no text to copy yet.');$('#dl').onclick=()=>ot.value?dlText(ot.value,f.name.replace(/\.[^.]+$/,'')+'.txt'):toast('There is no text to download yet.');$('#rs').onclick=()=>{z.innerHTML='';pick()};
  const run=async()=>{busy(go,1);$('#oe').innerHTML='';ot.readOnly=true;bf.style.width='0';const nm=OLG.find(o=>o[0]===$('#olang').value)[1].replace(/ \(.*\)/,'');pg.textContent='Loading the OCR engine…';
   try{await ldjs('https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js','Tesseract');
    const r=await Tesseract.recognize(f,$('#olang').value,{logger:m=>{if(typeof m.progress==='number'&&m.status==='recognizing text'){bf.style.width=Math.round(m.progress*100)+'%';pg.textContent=`Recognizing ${nm} text… ${Math.round(m.progress*100)}%`}else if(m.status)pg.textContent=`Preparing: ${m.status}…`}});
    const text=((r.data&&r.data.text)||'').trim();bf.style.width='100%';
    if(!text){$('#oe').innerHTML='<p class="er">No text was found. Try a sharper, larger image with good contrast, and choose the matching language.</p>';pg.textContent=''}else{ot.value=text;pg.textContent='Done. You can edit the text.'}
   }catch(e){bf.style.width='0';pg.textContent='';$('#oe').innerHTML=`<p class="er">${esc((e&&e.message)||String(e)||'Text recognition failed.')} If this is your first run, check your internet connection so the OCR files can download.</p>`}
   ot.readOnly=false;go.dataset.t='Extract again';busy(go,0)};
  go.onclick=run;$('#olang').onchange=()=>toast('Language changed. Click Extract again to apply it.');run()}
 pick()}
const LOGO={Instagram:'<svg viewBox="0 0 24 24" aria-hidden="true"><defs><radialGradient id="tn-ig" cx="26%" cy="104%" r="125%"><stop offset="0" stop-color="#FED576"/><stop offset=".26" stop-color="#F47133"/><stop offset=".61" stop-color="#BC3081"/><stop offset="1" stop-color="#4C63D2"/></radialGradient></defs><rect width="24" height="24" rx="6.2" fill="url(#tn-ig)"/><rect x="5.2" y="5.2" width="13.6" height="13.6" rx="4" fill="none" stroke="#fff" stroke-width="1.7"/><circle cx="12" cy="12" r="3.2" fill="none" stroke="#fff" stroke-width="1.7"/><circle cx="16.3" cy="7.7" r="1.05" fill="#fff"/></svg>',Facebook:'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="11.6" fill="#fff"/><path fill="#0866FF" d="M24 12.07C24 5.4 18.63 0 12 0S0 5.4 0 12.07C0 18.1 4.39 23.1 10.13 24v-8.44H7.08v-3.49h3.04V9.41c0-3.02 1.8-4.7 4.54-4.7 1.31 0 2.68.24 2.68.24v2.97h-1.5c-1.5 0-1.96.93-1.96 1.89v2.26h3.32l-.53 3.5h-2.8V24C19.62 23.1 24 18.1 24 12.07"/></svg>',YouTube:'<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#FF0000" d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/></svg>',LinkedIn:'<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#0A66C2" d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 0 1-2.063-2.065 2.064 2.064 0 1 1 2.063 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"/></svg>'};
const SPL={Instagram:{c:'#e1306c',g:'IG',p:[['Post (square)',1080,1080],['Post (portrait)',1080,1350],['Story',1080,1920],['Reel Cover',1080,1920],['Profile Picture',320,320]]},Facebook:{c:'#1877f2',g:'f',p:[['Post',1200,630],['Cover',820,312]]},YouTube:{c:'#ff0000',g:'▶',p:[['Thumbnail',1280,720],['Channel Banner',2560,1440]]},LinkedIn:{c:'#0a66c2',g:'in',p:[['Post',1200,627],['Cover',1584,396]]}};
function social(t){page(t,'<div id="z"></div>',['Upload an image.','Choose a platform and size; Fill / Crop is the default, or pick Fit.','Check the preview and download.'],['Are the sizes always current?','They are commonly used sizes. Platforms change recommendations, so use a custom size in Advanced Settings whenever you need to.']);
 const S={im:null,f:null,pl:'Instagram',pi:0,mode:'fill',bg:'#000000',fm:'image/png',cw:0,ch:0,view:'r'},z=$('#z');
 z.innerHTML=`<div class="sm"><div><div class="box"><div class="sn"><i>1</i>Upload Image</div><div id="dz"></div></div>
 <div class="box"><div class="sn"><i>2</i>Choose Platform &amp; Size</div><div class="plat" id="pl"></div><div class="lab">Preset size</div><div class="presets" id="ps"></div></div>
 <div class="box"><div class="sn"><i>3</i>Resize Mode</div><div class="modes"><label class="mode"><span><b>Fill / Crop</b><small>Cover &amp; crop</small></span><input type="radio" name="md" value="fill" checked></label><label class="mode"><span><b>Fit</b><small>Keep entire image</small></span><input type="radio" name="md" value="fit"></label></div>
 <details id="adv" style="margin-top:12px"><summary>Advanced Settings</summary><div class="row"><label>Width (px)<input id="w" type="number" min="16" max="8000"></label><label>Height (px)<input id="h" type="number" min="16" max="8000"></label></div><div class="row"><label>Padding color (Fit)<input id="bg" type="color" value="#000000"></label><label>Format<select id="fm"><option value="image/png">PNG</option><option value="image/jpeg">JPG</option><option value="image/webp">WebP</option></select></label></div></details></div></div>
 <div class="box"><div class="pvh"><span class="sn" style="margin:0"><i>4</i>Preview &amp; Download</span><span class="seg"><button id="vo" aria-pressed="false">Original</button><button id="vr" aria-pressed="true">Resized</button></span></div><div class="pv" id="pv"><p>Upload an image to see the preview.</p></div>
 <div class="sizes"><div><small>Original Size</small><b id="so">—</b></div><div><small>Output Size</small><b id="sp">—</b></div></div><div id="note"></div>
 <div class="row"><button id="rs">Reset</button><button class="pri" id="go" data-t="Download Image" disabled>Download Image</button></div></div></div>`;
 const oc=document.createElement('canvas'),vis=document.createElement('canvas');
 const dims=()=>{const p=SPL[S.pl].p[S.pi];return p?[p[1],p[2]]:[+$('#w').value,+$('#h').value]};
 const fillP=()=>{$('#ps').innerHTML=SPL[S.pl].p.map((p,i)=>`<button type="button" aria-pressed="${S.pi===i}" data-pi="${i}"><b>${p[0]}</b><small>${p[1]} × ${p[2]}</small></button>`).join('')+`<button type="button" aria-pressed="${S.pi<0}" data-pi="c"><b>Custom</b><small>Set in Advanced</small></button>`;document.querySelectorAll('[data-pi]').forEach(b=>b.onclick=()=>{S.pi=b.dataset.pi==='c'?-1:+b.dataset.pi;if(S.pi>=0)sync();else $('#adv').open=true;fillP();render()})};
 const fillT=()=>{$('#pl').innerHTML=Object.keys(SPL).map(k=>`<button aria-pressed="${k===S.pl}" data-p="${k}"><span class="pl">${LOGO[k]}</span>${k}</button>`).join('');document.querySelectorAll('[data-p]').forEach(b=>b.onclick=()=>{S.pl=b.dataset.p;S.pi=0;fillT();fillP();sync();render()})};
 const sync=()=>{const d=SPL[S.pl].p[S.pi];if(d){$('#w').value=d[1];$('#h').value=d[2]}};
 const render=()=>{const [cw,ch]=dims();S.cw=cw;S.ch=ch;$('#sp').textContent=cw&&ch?`${cw} × ${ch} px`:'—';if(!S.im){return}const W=S.im.naturalWidth,H=S.im.naturalHeight;$('#so').textContent=`${W} × ${H} px`;
  if(!(cw>=16&&ch>=16&&cw<=8000&&ch<=8000)){$('#note').innerHTML='<p class="er">Enter a width and height between 16 and 8000.</p>';$('#go').disabled=true;return}$('#note').innerHTML=cw>W||ch>H?'<p class="note">The output is larger than your original, so it may look slightly soft.</p>':'';$('#go').disabled=false;
  oc.width=cw;oc.height=ch;const x=oc.getContext('2d');x.imageSmoothingQuality='high';x.clearRect(0,0,cw,ch);if(S.fm==='image/jpeg'||S.mode==='fit'&&S.bg){x.fillStyle=S.mode==='fit'?S.bg:'#fff';if(S.fm==='image/jpeg'||S.mode==='fit')x.fillRect(0,0,cw,ch)}
  if(S.mode==='fill'){const s=Math.max(cw/W,ch/H),sw=cw/s,sh=ch/s;x.drawImage(S.im,(W-sw)/2,(H-sh)/2,sw,sh,0,0,cw,ch)}else{const s=Math.min(cw/W,ch/H),dw=W*s,dh=H*s;x.drawImage(S.im,(cw-dw)/2,(ch-dh)/2,dw,dh)}
  const src=S.view==='o'?S.im:oc,sw=S.view==='o'?W:cw,sh=S.view==='o'?H:ch,k=Math.min(1,900/Math.max(sw,sh));vis.width=Math.max(1,Math.round(sw*k));vis.height=Math.max(1,Math.round(sh*k));vis.getContext('2d').drawImage(src,0,0,vis.width,vis.height);if(!vis.parentNode)$('#pv').replaceChildren(vis)};
 const load=async f=>{if(!/^image\/(jpeg|png|webp)$/.test(f.type))return toast('Please choose a JPG, PNG or WebP image.');try{S.im=await readImg(f)}catch(e){return toast(e.message)}S.f=f;$('#dz').innerHTML=`<div class="file"><span class="n">${esc(f.name)}</span><small>${S.im.naturalWidth}×${S.im.naturalHeight} · ${sz(f.size)}</small></div><div class="row"><button id="chg">Change image</button></div>`;$('#chg').onclick=()=>{S.im=null;$('#go').disabled=true;$('#pv').innerHTML='<p>Upload an image to see the preview.</p>';$('#so').textContent='—';drop()};render()};
 const drop=()=>dropzone($('#dz'),{accept:'image/jpeg,image/png,image/webp',multiple:false,hint:'Supports: JPG, PNG, WebP',onFiles:([f])=>load(f)});
 fillT();fillP();sync();render();drop();
  const cust=()=>{if(S.pi!==-1){S.pi=-1;fillP()}render()};$('#w').oninput=cust;$('#h').oninput=cust;
 document.querySelectorAll('[name=md]').forEach(r=>r.onchange=()=>{S.mode=r.value;render()});$('#bg').oninput=e=>{S.bg=e.target.value;render()};$('#fm').onchange=e=>{S.fm=e.target.value;render()};
 const vw=v=>{S.view=v;$('#vo').setAttribute('aria-pressed',v==='o');$('#vr').setAttribute('aria-pressed',v==='r');vis.remove();render()};$('#vo').onclick=()=>{if(S.im)vw('o')};$('#vr').onclick=()=>{if(S.im)vw('r')};
 $('#rs').onclick=()=>social(t);
 $('#go').onclick=async()=>{const b=await new Promise(r=>oc.toBlob(r,S.fm,.92));if(!b||b.type!==S.fm)return toast('This browser cannot create that format. Try PNG or JPG.');const u=URL.createObjectURL(b);urls.push(u);const a=document.createElement('a');a.href=u;a.download=S.f.name.replace(/\.[^.]+$/,'')+`-${S.cw}x${S.ch}.${EXT[S.fm]}`;a.click();toast('Image downloaded ('+sz(b.size)+')')}}
const RXW="onmessage=e=>{const d=e.data;try{const r=new RegExp(d.p,d.f.includes('g')?d.f:d.f+'g'),o=[];let m;while((m=r.exec(d.t))&&o.length<1000){o.push({i:m.index,s:m[0],g:m.slice(1),n:m.groups||null});if(m[0]==='')r.lastIndex++}postMessage({o:o,cap:o.length>=1000})}catch(x){postMessage({err:x.message})}}";
const RXE=[['Email','[\\w.+-]+@[\\w-]+\\.[\\w.]+','Write to hello@example.com or sales@shop.co.uk today.'],['URL','https?:\\/\\/[^\\s]+','Visit https://toolnest.example/tools/ or http://example.org now.'],['Date (YYYY-MM-DD)','\\d{4}-\\d{2}-\\d{2}','Born 1999-04-12, joined 2021-09-30.'],['Hex color','#(?:[0-9a-fA-F]{3}){1,2}\\b','Use #7652F6, #fff and #398BFF.'],['Words starting with a capital','\\b[A-Z][a-z]+\\b','Alice met Bob in Paris last May.']];
function regex(t){page(t,`<div class="panel"><div class="row"><label style="flex:1;min-width:240px">Regular expression<input id="rx" spellcheck="false" autocomplete="off" placeholder="Type a pattern, e.g. \\d+" style="width:100%;font-family:ui-monospace,monospace"></label>${['g','i','m','s','u'].map(f=>`<label style="flex-direction:row;align-items:center;gap:6px"><input type="checkbox" data-f="${f}" ${f==='g'?'checked':''}>${f}</label>`).join('')}</div><div class="chips" id="ex"></div><label>Test text<textarea id="tt" spellcheck="false"></textarea></label><div id="msg" aria-live="polite" style="margin-top:10px"></div><h3>Highlighted matches</h3><pre id="hl" class="rxhl"></pre><div id="det"></div><div class="row"><button id="cl">Clear</button></div></div>`,['Type a regular expression and choose its flags.','Paste or type the text to test, or try an example.','See matches highlighted, with positions and groups listed below.'],['Which regex flavor is this?','JavaScript (ECMAScript). Other languages, such as Python or PCRE, can differ slightly.']);
 const WU=URL.createObjectURL(new Blob([RXW],{type:'text/javascript'}));urls.push(WU);let w,tm,seq=0;
 $('#ex').innerHTML=RXE.map((e,i)=>`<a href="#" data-e="${i}">${e[0]}</a>`).join('');
 const run=()=>{clearTimeout(tm);tm=setTimeout(()=>{const p=$('#rx').value,txt=$('#tt').value,f=[...document.querySelectorAll('[data-f]:checked')].map(x=>x.dataset.f).join(''),my=++seq;if(w)w.terminate();$('#det').innerHTML='';$('#hl').innerHTML=esc(txt);
  if(!p){$('#msg').innerHTML='<p class="note">Type an expression to start.</p>';return}
  try{new RegExp(p,f)}catch(e){$('#msg').innerHTML=`<p class="er">Invalid expression: ${esc(e.message)}</p>`;return}
  if(txt.length>200000){$('#msg').innerHTML='<p class="er">The test text is too long. The limit is 200,000 characters.</p>';return}
  w=new Worker(WU);const kill=setTimeout(()=>{w.terminate();if(my===seq)$('#msg').innerHTML='<p class="er">This expression is taking too long and was stopped. It may be backtracking heavily, so try a simpler pattern.</p>'},1500);
  w.onmessage=e=>{clearTimeout(kill);if(my!==seq)return;const d=e.data;if(d.err){$('#msg').innerHTML=`<p class="er">${esc(d.err)}</p>`;return}let o=d.o;if(!f.includes('g'))o=o.slice(0,1);
   let h='',last=0;o.forEach(m=>{h+=esc(txt.slice(last,m.i))+'<mark>'+esc(m.s)+'</mark>';last=m.i+m.s.length});$('#hl').innerHTML=h+esc(txt.slice(last));
   $('#msg').innerHTML=o.length?`<p class="ok">${o.length} match${o.length>1?'es':''}${d.cap&&f.includes('g')?' (showing the first 1,000)':''}</p>`:'<p class="note">No matches found.</p>';
   if(o.length)$('#det').innerHTML='<div style="overflow-x:auto"><table class="mt"><tr><th>#</th><th>Match</th><th>Index</th><th>Groups</th></tr>'+o.slice(0,50).map((m,i)=>`<tr><td>${i+1}</td><td><code>${esc(m.s)||'(empty)'}</code></td><td>${m.i}</td><td>${m.g.length?m.g.map((g,k)=>`${k+1}: ${g===undefined?'—':esc(g)}`).join('<br>'):'—'}${m.n?'<br>'+Object.entries(m.n).map(([k,v])=>esc(k)+': '+esc(v)).join('<br>'):''}</td></tr>`).join('')+'</table></div>'+(o.length>50?'<p class="note">Showing details for the first 50 matches.</p>':'');
  };w.postMessage({p:p,f:f,t:txt})},200)};
 $('#rx').oninput=run;$('#tt').oninput=run;document.querySelectorAll('[data-f]').forEach(c=>c.onchange=run);
 document.querySelectorAll('[data-e]').forEach(a=>a.onclick=e=>{e.preventDefault();const x=RXE[+a.dataset.e];$('#rx').value=x[1];$('#tt').value=x[2];run()});
 $('#cl').onclick=()=>{$('#rx').value='';$('#tt').value='';run()};run()}
function xmlParse(s){if(!s.trim())throw new Error('Paste some XML first.');const d=new DOMParser().parseFromString(s,'application/xml'),e=d.querySelector('parsererror');
 if(e){const t=(e.textContent||'').replace(/Below is a rendering.*$/is,'').replace(/\s+/g,' ').trim(),m=t.match(/line (\d+)(?: at)? column (\d+)[^:]*:?\s*(.*)/i)||t.match(/Line Number (\d+), Column (\d+):?\s*(.*)/i);throw new Error(m?`Line ${m[1]}, column ${m[2]}: ${(m[3]||'not well-formed XML').slice(0,160)}`:t.slice(0,200))}return d}
const xe=s=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'),xa=s=>xe(s).replace(/"/g,'&quot;');
function xser(n,ind,min,dp){const pad=min?'':ind.repeat(dp),nl=min?'':'\n';
 if(n.nodeType===1){const at=[...n.attributes].map(a=>` ${a.name}="${xa(a.value)}"`).join(''),k=[...n.childNodes].filter(c=>!(c.nodeType===3&&!c.nodeValue.trim()));
  if(!k.length)return pad+`<${n.nodeName}${at}/>`;if(k.length===1&&k[0].nodeType===3)return pad+`<${n.nodeName}${at}>${xe(k[0].nodeValue.trim())}</${n.nodeName}>`;
  return pad+`<${n.nodeName}${at}>`+nl+k.map(c=>xser(c,ind,min,dp+1)).join(nl)+nl+pad+`</${n.nodeName}>`}
 if(n.nodeType===3)return pad+xe(n.nodeValue.trim());if(n.nodeType===4)return pad+`<![CDATA[${n.nodeValue}]]>`;if(n.nodeType===8)return pad+`<!--${n.nodeValue}-->`;if(n.nodeType===7)return pad+`<?${n.target} ${n.data}?>`;return ''}
const xout=(s,min)=>{const d=xmlParse(s),ind=$('#ind').value==='tab'?'\t':' '.repeat(+$('#ind').value),dec=(s.match(/^\s*<\?xml[^?]*\?>/)||[''])[0].trim(),nl=min?'':'\n';return (dec?dec+nl:'')+[...d.childNodes].filter(c=>c.nodeType!==10).map(c=>xser(c,ind,min,0)).join(nl)};
const SQLU='https://cdn.jsdelivr.net/npm/sql-formatter@15.4.5/dist/sql-formatter.min.js';
const sqlMin=s=>{if(!s.trim())throw new Error('Paste some SQL first.');return s.replace(/('(?:[^']|'')*'|"(?:[^"]|"")*"|`[^`]*`)|(?:\s+|--[^\n]*|\/\*[\s\S]*?\*\/)+/g,(m,q)=>q||' ').trim()};
const sqlBasic=s=>'-- Basic formatting (the sql-formatter library could not be loaded)\n'+sqlMin(s).replace(/\b(select|from|where|group by|order by|having|limit|union all|union|insert into|values|update|set|delete from|left join|right join|inner join|full join|join)\b/gi,m=>'\n'+m.toUpperCase()).trim();
async function sqlFmt(s){if(!s.trim())throw new Error('Paste some SQL first.');try{await ldjs(SQLU,'sqlFormatter');return window.sqlFormatter.format(s,{language:$('#dl_').value,tabWidth:+$('#ind').value||2,keywordCase:'upper'})}catch(e){if(window.sqlFormatter&&e&&e.message&&!/load/i.test(e.message))throw new Error('Could not format this SQL: '+e.message.split('\n')[0]);return sqlBasic(s)}}
Object.assign(IMPL,{'image-to-text':ocr,'social-media-image-resizer':social,'image-watermark':wmark,'regex-tester':regex,
'xml-formatter':t=>tx(t,{lab:'XML',ext:'.xml',opts:'<div class="row"><label>Indent<select id="ind"><option>2</option><option>4</option><option value="tab">Tab</option></select></label></div>',btns:[['Format',s=>xout(s,0)],['Minify',s=>xout(s,1)],['Validate',s=>{const d=xmlParse(s);return `Valid XML. Root element: <${d.documentElement.nodeName}>, ${d.getElementsByTagName('*').length} elements in total.`}]],faq:['Does this check a schema?','No. It checks that the XML is well-formed. It does not validate against an XSD or DTD.']}),
'sql-formatter':t=>tx(t,{lab:'SQL',ext:'.sql',opts:'<div class="row"><label>Dialect<select id="dl_"><option value="sql">Standard SQL</option><option value="mysql">MySQL</option><option value="postgresql">PostgreSQL</option><option value="sqlite">SQLite</option><option value="tsql">SQL Server (T-SQL)</option><option value="plsql">Oracle (PL/SQL)</option></select></label><label>Indent<select id="ind"><option>2</option><option>4</option></select></label></div>',btns:[['Format',sqlFmt],['Minify',sqlMin]],faq:['Does it run my SQL?','No. This tool only formats text. It never runs queries or connects to a database.']})});
IMPL['image-converter']=converter;
function tools(){
 let c='all';$('#tb').hidden=false;$('#trow').hidden=false;
 const draw=()=>{const v=$('#q').value.toLowerCase(),l=T.filter(t=>(c==='all'||t.c===c)&&(t.n+' '+t.d).toLowerCase().includes(v));if($('#so').value==='a')l.sort((a,b)=>a.n.localeCompare(b.n));
  $('#cnt').textContent=`Showing ${l.length} of ${T.length} tools`;$('#gr').innerHTML=l.map(t=>`<a class="tc" data-c="${t.c}" href="/${t.id}/"><span class="ic">${ic(t)}</span><span><b>${t.n}</b><em>${CAT[t.c]}</em><small>${t.d}</small></span></a>`).join('')||'<p class="note">No tools match your search.</p>';
  $('#tb').innerHTML=[['all','All Tools']].concat(Object.keys(CAT).map(k=>[k,CAT[k]])).map(([k,n])=>`<button role="tab" aria-selected="${k===c}" data-c="${k}">${n}</button>`).join('');document.querySelectorAll('[data-c]').forEach(b=>b.onclick=()=>{c=b.dataset.c;draw()})};
 $('#q').oninput=draw;$('#so').onchange=draw;fillIcons(app);draw()}
function cat(k){fillIcons(app);initCars(app)}
/* Heavy libraries load only on the tools that use them (they are no longer loaded on every page). */
const LIBS={pdflib:['PDFLib','https://cdnjs.cloudflare.com/ajax/libs/pdf-lib/1.17.1/pdf-lib.min.js'],jszip:['JSZip','https://cdnjs.cloudflare.com/ajax/libs/jszip/3.10.1/jszip.min.js']};
const needs=t=>[...(t.c==='pdf'?['pdflib']:[]),...(['split-pdf','image-converter'].includes(t.id)?['jszip']:[])];
const useLib=k=>window[LIBS[k][0]]?Promise.resolve():loadJs(LIBS[k][1]);
/* Page content, title, description and canonical come from the server-rendered HTML and are never changed here. */
function route(){cleanup();markNav();const h=location.pathname.replace(/^\/|\/$/g,''),t=T.find(x=>x.id===h);
 const k=Object.keys(CS).find(x=>CS[x]===h);
 if(t)Promise.all(needs(t).map(useLib)).then(()=>IMPL[t.id](t)).catch(e=>{const el=$('#tool');if(el)el.innerHTML='<p class="er">This tool could not start. Check your connection and reload the page.</p>';console.error(e)});
 else if(h==='tools')tools();else if(k)cat(k);else home()}

(function(){const nav=$('.links');if(!nav)return;const hd=nav.closest('header'),mg=document.createElement('div');mg.className='mega';mg.id='mega';mg.hidden=true;hd.appendChild(mg);let tm,sup=false;
 const k2=Object.fromEntries(Object.entries(CS).map(([k,v])=>['/'+v+'/',k])),links=[...nav.querySelectorAll('a')];
 const close=()=>{mg.hidden=true;links.forEach(x=>{x.classList.remove('act');x.removeAttribute('aria-expanded')})};
 const open=(a,k)=>{clearTimeout(tm);mg.innerHTML=`<div class="mh"><b>${CAT[k]}</b><span>${CD[k]}</span></div><div class="mgrid">${T.filter(t=>t.c===k).map(t=>`<a href="/${t.id}/"><span class="ic">${ic(t)}</span><span><b>${t.n}</b><small>${t.d}</small></span></a>`).join('')}</div><a class="mall" href="/${CS[k]}/">View all ${CAT[k]} →</a>`;mg.hidden=false;links.forEach(x=>{x.classList.toggle('act',x===a);if(x===a)x.setAttribute('aria-expanded','true');else x.removeAttribute('aria-expanded')})};
 const later=()=>{clearTimeout(tm);tm=setTimeout(close,200)};
 links.forEach(a=>{const k=k2[new URL(a.href).pathname];if(!k){a.addEventListener('mouseenter',close);a.addEventListener('focus',close);return}a.setAttribute('aria-haspopup','true');a.addEventListener('mouseenter',()=>open(a,k));a.addEventListener('focus',()=>{if(sup){sup=false;return}open(a,k)});
  a.addEventListener('keydown',e=>{if(e.key==='ArrowDown'&&!mg.hidden){e.preventDefault();const f=mg.querySelector('a');if(f)f.focus()}})});
 hd.addEventListener('mouseleave',later);mg.addEventListener('mouseenter',()=>clearTimeout(tm));
 hd.addEventListener('focusout',e=>{if(!hd.contains(e.relatedTarget))later()});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!mg.hidden){const a=links.find(x=>x.classList.contains('act'));const inside=mg.contains(document.activeElement);close();if(a&&inside){sup=true;a.focus()}}})})();
if(app){
 // Enhance the server-rendered page after React has hydrated (load event), so we never change DOM that React is still checking.
 let done=false;const mount=()=>{if(done)return;done=true;try{route()}catch(e){const el=$('#tool');if(el)el.innerHTML='<p class="er">Sorry, this tool could not load. Please refresh.</p>';console.error(e)}};
 const start=()=>requestAnimationFrame(()=>setTimeout(mount,0));
 document.readyState==='complete'?start():addEventListener('load',start,{once:true});
}
