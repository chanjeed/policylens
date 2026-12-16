// From repository root: node docs/user-manual/build.cjs
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { pathToFileURL } = require('node:url')
const { chromium } = require('../../frontend/node_modules/playwright')
const screens = require('./screens.json')
const read = name => fs.readFileSync(path.join(__dirname, name), 'utf8')
const pdf = path.resolve(__dirname, '../customer/04-user-guide/PolicyLens_User_Manual.pdf')
const pad = n => String(n).padStart(2, '0')
const rich = s => s.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replace(/\*([^*]+)\*/g, '<b>$1</b>')
const pages = [], used = new Set(['workbench'])
let chapter, page
for (const line of read('guide.txt').split('--- Internal text reference ---')[0].split(/\r?\n/).filter(Boolean)) {
  const data = line.slice(2).split(' | ')
  if (line.startsWith('## ')) {
    const [title, role, hint] = line.slice(3).split(' | ')
    chapter = {title, role, hint}
  } else if (line.startsWith('# ')) {
    page = {title:data[0], chapter, shots:[], steps:[], rows:[]}
    page.number=pages.length+3
    page.chapter={...chapter,start:page.number,number:pad(pages.length+1)}
    pages.push(page)
  } else if (line.startsWith('@ ')) page.shots.push(data)
  else if (line.startsWith('- ')) page.steps.push(data[0])
  else if (line.startsWith(': ')) page.rows.push(data)
  else if (line.startsWith('+ ')) page.check = data[0]
  else if (line.startsWith('! ')) page.note = data[0]
  else { assert(!page.intro, line); page.intro = line }
}
const chapters = pages.map(p => ({...p.chapter,title:p.title}))
const total = pages.length+2
const brand = '<span class="brand"><i></i>PolicyLens</span>'
function frame(n, chapter, body) {
  return '<section id="p'+n+'"><header>'+brand+'<a href="#p2">CONTENTS</a><strong>'+chapter+'</strong></header>'+
    '<main>'+body+'</main><footer><span>PolicyLens &nbsp; / &nbsp; User Manual</span><span>PROTOTYPE &nbsp; • &nbsp; SYNTHETIC CASES</span><b>'+pad(n)+' &nbsp; / &nbsp; '+total+'</b></footer></section>'
}
function render(p) {
  let num = 0
  const ch = p.chapter
  const figures = p.shots.map(([id,caption]) => {
    const {width:original,height:h,marks} = screens[id]
    const w = original
    used.add(id)
    const pins = marks.map(([x,y,a,b]) => {
      assert(x>=0 && y>=0 && x+a<=w+1 && y+b<=h+1, id)
      const pos = 'left:'+100*x/w+'%;top:'+100*y/h+'%;width:'+100*a/w+'%;height:'+100*b/h+'%'
      const placements = {tabs:{2:'above'},rules:{1:'above'},find:{1:'above'},request:{3:'above'},verify:{2:'right'}}
      const side = placements[id]?.[num] || ''
      return '<em style="'+pos+'"><i class="'+side+'">'+(++num)+'</i></em>'
    }).join('')
    return '<figure><div class="photo" data-w="'+w+'" data-h="'+h+'" data-id="'+id+'"><span class="window"><img style="width:'+100*original/w+'%" src="screens/'+id+'.png" alt="'+rich(caption)+'"></span>'+pins+'</div><figcaption>'+rich(caption)+'</figcaption></figure>'
  }).join('')
  assert.equal(num,p.steps.length,p.title)
  const steps = p.steps.map((s,i)=>'<li><i>'+(i+1)+'</i><span>'+rich(s)+'</span></li>').join('')
  const rows = p.rows.map(([key,value])=>'<div><dt>'+rich(key)+'</dt><dd>'+rich(value)+'</dd></div>').join('')
  const body = '<div class="kicker">'+rich(ch.role)+'</div><h1>'+rich(p.title)+'</h1><p class="dek">'+rich(p.intro)+'</p>'+
    (figures?'<article>'+figures+'</article>':'')+(steps?'<ol>'+steps+'</ol>':'')+(rows?'<dl>'+rows+'</dl>':'')+
    '<aside><div><b>Check</b><span>'+rich(p.check)+'</span></div>'+
    (p.note?'<div><b>Note</b><span>'+rich(p.note)+'</span></div>':'')+'</aside>'
  return frame(p.number,ch.number+' &nbsp; / &nbsp; '+rich(ch.title),body)
}
const cover = '<section class="cover"><header>'+brand+'<strong>PRIOR AUTHORIZATION</strong></header><div class="covertext"><div class="kicker">REVIEWER WALKTHROUGH</div><h1>PolicyLens<br>User Manual</h1><p>Review evidence, request missing records<br>and verify a signed decision.</p></div><div class="hero"><img src="screens/workbench.png" alt="PolicyLens review workbench"></div><footer><span>Prototype &nbsp; / &nbsp; Synthetic cases only</span><b>16 December 2026</b></footer></section>'
const toc = frame(2,'User Manual','<div class="kicker">Reviewer walkthrough</div><h1>Contents</h1><p class="dek">Start with MRI-1042. The later examples use separate cases for policy changes and signatures. Screens show the current interface with simulated data and responses. Use synthetic cases only.</p><nav>'+
  chapters.map(c=>'<a href="#p'+c.start+'"><strong>'+c.number+'</strong><div><b>'+rich(c.title)+'</b><small>'+rich(c.hint)+'</small></div><strong>'+pad(c.start)+'</strong></a>').join('')+'</nav><p class="key"><i>1</i> Match each numbered outline on the screen to the step with the same number.</p>')
const html = '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>PolicyLens User Manual</title><style>'+read('print.css')+'</style></head><body>'+cover+toc+pages.map(render).join('')+'</body></html>'
assert.deepEqual([...used].sort(),Object.keys(screens).sort())
assert.deepEqual(fs.readdirSync(path.join(__dirname,'screens')).filter(name=>name.endsWith('.png')).sort(),
  [...used].map(id=>id+'.png').sort(), 'Remove obsolete captures or restore missing screens')
fs.mkdirSync(path.dirname(pdf),{recursive:true})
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
              const max = 636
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
      const data = await tab.pdf({format:'A4',preferCSSPageSize:true,printBackground:true,tagged:true,outline:true})
      fs.writeFileSync(pdf,data)
      console.log(total+' pages, '+used.size+' screenshots, '+pages.reduce((n,p)=>n+p.steps.length,0)+' numbered steps')
    } finally {fs.unlinkSync(local)}
  } finally {await browser.close()}
}
build().catch(e=>{console.error(e);process.exitCode=1})
