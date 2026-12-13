// From repository root: node docs/user-manual/build.cjs
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { pathToFileURL } = require('node:url')
const { chromium } = require('../../frontend/node_modules/playwright')
const screens = require('./screens.json')
const read = name => fs.readFileSync(path.join(__dirname, name), 'utf8')
const pdf = path.resolve(__dirname, '../PolicyLens_User_Manual_EN.pdf')
const pad = n => String(n).padStart(2, '0')
const rich = s => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replace(/\*([^*]+)\*/g, '<b>$1</b>')
const chapters = [], pages = [], used = new Set(['welcome'])
let chapter, page
for (const line of read('guide.txt').split(/\r?\n/).filter(Boolean)) {
  const data = line.slice(2).split(' | ')
  if (line.startsWith('## ')) {
    const [title, role, hint] = line.slice(3).split(' | ')
    chapter = {title, role, hint, number:pad(chapters.length+1), start:pages.length+3}
    chapters.push(chapter)
  } else if (line.startsWith('# ')) {
    page = {title:data[0], chapter, number:pages.length+3, shots:[], steps:[], rows:[]}
    pages.push(page)
  } else if (line.startsWith('@ ')) page.shots.push(data)
  else if (line.startsWith('- ')) page.steps.push(data[0])
  else if (line.startsWith(': ')) page.rows.push(data)
  else if (line.startsWith('+ ')) page.check = data[0]
  else if (line.startsWith('! ')) page.note = data[0]
  else { assert(!page.intro, line); page.intro = line }
}
const total = pages.length+2
const brand = '<span class="brand"><i></i>PolicyLens</span>'
function frame(n, chapter, body) {
  return '<section id="p'+n+'"><header>'+brand+'<a href="#p2">CONTENTS</a><strong>'+chapter+'</strong></header>'+
    '<main>'+body+'</main><footer><span>PolicyLens &nbsp; / &nbsp; User Manual</span><span>TRAINING EDITION &nbsp; • &nbsp; EN</span><b>'+pad(n)+' &nbsp; / &nbsp; '+total+'</b></footer></section>'
}
function render(p) {
  let num = 0
  const ch = p.chapter
  const figures = p.shots.map(([id,caption]) => {
    const {width:original,height:h,marks} = screens[id]
    // Keep the receipt and reference legible beside the intake form.
    const w = id === 'merged' ? 365 : original
    used.add(id)
    const pins = marks.map(([x,y,a,b]) => {
      assert(x>=0 && y>=0 && x+a<=w+1 && y+b<=h+1, id)
      const pos = 'left:'+100*x/w+'%;top:'+100*y/h+'%;width:'+100*a/w+'%;height:'+100*b/h+'%'
      const rightPins = {switch:[1], original:[1], receipt:[0], merged:[0], rule:[1], metadata:[0,1], 'confirm-records':[5], 'intake-active':[0], 'correct-fields':[1]}
      const side = id==='filter' && num===2 ? 'above' : rightPins[id]?.includes(num) ? 'right' : 'left'
      return '<em style="'+pos+'"><i class="'+side+'">'+(++num)+'</i></em>'
    }).join('')
    return '<figure><div class="photo" data-w="'+w+'" data-h="'+h+'" data-id="'+id+'"><span class="window"><img style="width:'+100*original/w+'%" src="screens/'+id+'.png" alt="'+rich(caption)+'"></span>'+pins+'</div><figcaption>'+rich(caption)+'</figcaption></figure>'
  }).join('')
  assert.equal(num,p.steps.length,p.title)
  const steps = p.steps.map((s,i)=>'<li><i>'+(i+1)+'</i><span>'+rich(s)+'</span></li>').join('')
  const rows = p.rows.map(([key,value])=>'<div><dt>'+rich(key)+'</dt><dd>'+rich(value)+'</dd></div>').join('')
  const body = '<div class="kicker">'+ch.number+'.'+(p.number-ch.start+1)+' &nbsp; / &nbsp; '+rich(ch.role)+'</div><h1>'+rich(p.title)+'</h1><p class="dek">'+rich(p.intro)+'</p>'+
    (figures?'<article class="'+(p.shots[0][0]==='match'?'pair':'')+'">'+figures+'</article>':'')+(steps?'<ol>'+steps+'</ol>':'')+(rows?'<dl>'+rows+'</dl>':'')+
    '<aside><div><b>Check</b><span>'+rich(p.check)+'</span></div>'+
    (p.note?'<div><b>Note</b><span>'+rich(p.note)+'</span></div>':'')+'</aside>'
  return frame(p.number,ch.number+' &nbsp; / &nbsp; '+rich(ch.title),body)
}
const cover = '<section class="cover"><header>'+brand+'<strong>PRIOR AUTHORIZATION</strong></header><div class="covertext"><div class="kicker">TRAINING EDITION &nbsp; / &nbsp; ENGLISH</div><h1>PolicyLens<br>User Manual</h1><p>From request intake to physician review<br>and policy management</p></div><div class="hero"><img src="screens/welcome.png" alt="PolicyLens review workbench"></div><footer><span>Synthetic cases only</span><b>13 December 2026</b></footer></section>'
const toc = frame(2,'User Manual','<div class="kicker">Navigation</div><h1>Contents</h1><p class="dek">Select a chapter to open it. Use Contents at the top of any page to return here.</p><nav>'+
  chapters.map(c=>'<a href="#p'+c.start+'"><strong>'+c.number+'</strong><div><b>'+rich(c.title)+'</b><small>'+rich(c.hint)+'</small></div><strong>'+pad(c.start)+'</strong></a>').join('')+'</nav><p class="key"><i>1</i> Match each numbered outline on the screen to the step with the same number.</p>')
const html = '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>PolicyLens User Manual</title><style>'+read('print.css')+'</style></head><body>'+cover+toc+pages.map(render).join('')+'</body></html>'
assert.equal(used.size,Object.keys(screens).length)
async function build() {
  const browser = await chromium.launch({channel:'chromium'})
  try {
    const tab = await browser.newPage()
    // Load from disk so local images are allowed and anchor links stay internal.
    const local = path.join(__dirname,'.print-'+process.pid+'.html')
    fs.writeFileSync(local,html,{flag:'wx'})
    try {
      await tab.goto(pathToFileURL(local).href)
      await tab.emulateMedia({media:'print'})
      const problems = await tab.evaluate(async()=>{
        await document.fonts.ready
        await Promise.all([...document.images].map(img=>img.decode()))
        const issues=[]
        for (const main of document.querySelectorAll('main')) {
          const photos=[...main.querySelectorAll('.photo')]
          const aside=main.querySelector('aside')
          if(aside) aside.style.marginTop='0'
          const end = ()=>main.lastElementChild.getBoundingClientRect().bottom
          const limit = main.getBoundingClientRect().bottom
          const size = scale=>{
            for (const el of photos) {
              const {w,h} = el.dataset
              const max = {match:370,merged:232}[el.dataset.id] || 636
              const width = Math.min(max,w*1.5,475*w/h)*scale
              el.style.width = width+'px'
              el.style.height = width*h/w+'px'
            }
          }
          // Give small UI details as much room as the printed text permits.
          let low=0, high=1
          for(let i=0;i<12 && photos.length;i++) {
            const k=(low+high)/2
            size(k)
            if(end()>limit-3) high=k
            else low=k
          }
          if(photos.length) size(low)
          const room=limit-end()
          if(room>15 && main.querySelector('aside')) {
            main.style.rowGap = Math.min(34,12+Math.floor((room-4)/(main.children.length-1)))+'px'
          }
          if(aside) aside.style.marginTop='auto'
          if(end()>limit+1 || main.scrollWidth>main.clientWidth+1) issues.push([main.parentNode.id,'overflow',end()-limit])
          for (const el of photos) {
            const img=el.querySelector('img')
            if(el.clientWidth<Math.min(200,el.dataset.w*.32)) issues.push([img.alt,'too small',el.clientWidth])
            const bounds=img.getBoundingClientRect()
            if(Math.abs(bounds.height-bounds.width*img.naturalHeight/img.naturalWidth)>1) issues.push([img.alt,'aspect'])
            for(const mark of el.querySelectorAll('i')) {
              const r=mark.getBoundingClientRect()
              if(r.left<32 || r.right>765) issues.push([img.alt,'pin bounds'])
            }
          }
        }
        return issues
      })
      if(problems.length) throw Error(JSON.stringify(problems))
      await tab.pdf({path:pdf,format:'A4',preferCSSPageSize:true,printBackground:true,tagged:true,outline:true})
      console.log(total+' pages, '+used.size+' screenshots, '+pages.reduce((n,p)=>n+p.steps.length,0)+' numbered steps')
    } finally {fs.unlinkSync(local)}
  } finally {await browser.close()}
}
build().catch(e=>{console.error(e);process.exitCode=1})
