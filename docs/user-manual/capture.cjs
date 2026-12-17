// Local-only reviewer walkthrough. Use the current frontend and intercept every API call.
const {chromium} = require('../../frontend/node_modules/playwright')
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const base = new URL(process.argv[2])
assert(['localhost','127.0.0.1'].includes(base.hostname))
const out = path.resolve(process.argv[3])
fs.mkdirSync(out,{recursive:true})
const policy = {id:'SYN-001',title:'Lumbar MRI',record_id:'edition-a',version:'1'}
const citation = {document_id:'note',page:1,text:'Lumbar MRI requested after six weeks of conservative care.'}
const criteria = [
  {criterion_id:'SYN-001-C1',description:'A clinician requests a lumbar MRI.',status:'met',policy_page:1,citation},
  {criterion_id:'SYN-001-C2',description:'Six weeks of conservative care are documented.',status:'met',policy_page:1,citation},
  {criterion_id:'SYN-001-C3',description:'The packet includes a conservative care summary.',status:'unclear',policy_page:2,required_documents:['Conservative care summary']}
]
const mri = {id:'MRI-1042',external_id:'MRI-1042',service_code:'SYN-SVC-001',service_name:'Lumbar MRI',
  received_at:'2026-12-14T10:00:00Z',due_at:'2026-12-17T10:00:00Z',urgency:'expedited',
  assigned_to:null,status:'needs_review',document_version:1,analysis_status:'completed',
  clinical_summary:[citation],ai_recommendation:'pend_for_review',applied_policy:policy,policy_id:policy.id,policy_version:'1',
  documents:[{id:'note',name:'Clinical document 1',page_count:1}],criteria,
  nurse_approval_blocker:'Requires physician review.',history:[]}
function complete(id) {
  return {...mri,id,external_id:id,status:'ready',urgency:'standard',due_at:'2026-12-21T10:00:00Z',
    assigned_to:'physician',ai_recommendation:'approve',nurse_approval_blocker:null,
    documents:[...mri.documents,{id:'summary',name:'Care summary',page_count:1}],
    criteria:[...criteria.slice(0,2),{...criteria[2],status:'met',citation:{document_id:'summary',page:1,text:'Conservative care summary attached.'}}]}
}
const second = {...complete('MRI-1043'),document_version:2,second_review_pending:true,status:'awaiting_second_review',nurse_approval_blocker:'Requires physician review.'}
const change = {...complete('MRI-1044'),policy_change:{reason:'edition_changed',previous_status:'retired',can_reanalyze:true,
  current:{...policy,record_id:'edition-b',version:'2',effective_date:'2026-12-01'}}}
const clear = {...complete('MRI-1045'),assigned_to:'nurse'}
const cases = [mri,second,change,clear]
const notes = []
const screens = {}
let account=null
async function respond(route) {
  const req=route.request(), url=new URL(req.url()), key=url.pathname
  if(url.origin!==base.origin) return route.abort()
  if(!key.startsWith('/api/')) return route.continue()
  const json = data=>route.fulfill({json:data})
  if(key==='/api/demo-usernames')return json(['nurse','physician','second-physician'])
  if(key==='/api/session' && req.method()==='POST')account=req.postDataJSON().username
  if(!account)return route.fulfill({status:401,json:{detail:'authentication_required'}})
  if(key==='/api/demo-accounts')return json([{id:'nurse',label:'Nurse reviewer'},{id:'physician',label:'Physician reviewer'}])
  const role=account==='second-physician'?'physician':account
  if(key==='/api/session')return json({account,role,capabilities:['upload','review_documents','copilot','retry_analysis',...(role==='nurse'?['approve_clear']:['unmask','decide'])]})
  if(key==='/api/cases')return json({cases})
  if(key.endsWith('/feedback') && req.method()==='GET')return json({candidate:null,fixtures:[]})
  if(key==='/api/cases/assignees')return json({assignees:[{account:'physician',role:'physician'}]})
  const entry=cases.find(c=>key.split('/')[3]===c.id)
  if(entry && key==='/api/cases/'+entry.id)return json(entry)
  if(key.endsWith('/reviewer-notes')){
    if(req.method()==='GET')return json({notes})
    const note={id:'1',account,role,text:req.postDataJSON().text,created_at:'2026-12-16T09:05:00Z'}
    notes.push(note)
    return json(note)
  }
  if(key.endsWith('/copilot/stream')){
    const answer={mode:'agent',answer:'Check for a separate conservative care summary. The note reports six weeks of care but does not verify that the summary was attached.',citations:[citation]}
    return route.fulfill({contentType:'text/event-stream',body:'event: result\ndata: '+JSON.stringify(answer)+'\n\nevent: done\ndata: {}\n\n'})
  }
  if(key.endsWith('/decisions') && entry===second){
    assert.equal(account,'second-physician')
    assert.equal(req.postDataJSON().outcome,'approved')
    Object.assign(second,{status:'approved',final_decision:'approved',second_review_pending:false,history:[
      {event:'decision',outcome:'approved',actor:account,at:'2026-12-16T09:00:00Z',reason:req.postDataJSON().reason},
      {event:'decision',outcome:'awaiting_second_review',actor:'physician',at:'2026-12-16T08:00:00Z',reason:'All required records verified.'}]})
    return json(second)
  }
  if(key.endsWith('/assignment')){
    entry.assigned_to=req.postDataJSON().assigned_to
    return json({assigned_to:entry.assigned_to})
  }
  throw new Error('Unexpected API call '+key)
}
async function capture(browser) {
  const page=await browser.newPage({baseURL:base.href,locale:'en-US',timezoneId:'UTC',viewport:{width:1320,height:1040},deviceScaleFactor:2,serviceWorkers:'block'})
  page.setDefaultTimeout(5000)
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  await page.clock.setFixedTime(new Date('2026-12-16T09:15:00Z'))
  await page.route('**/*',respond)
  const loc=s=>page.locator(s)
  const button=name=>page.getByRole('button',{name,exact:typeof name==='string'})
  const region=name=>page.getByRole('region',{name,exact:true})
  const panel=name=>page.getByRole('heading',{name,exact:true}).locator('xpath=ancestor::*[self::section or self::aside][1]')
  const open=async item=>{
    await page.goto('/cases/'+item.id)
    await loc('#overview-title').waitFor()
  }
  async function shot(id,box,...pins){
    console.log('Capture',id)
    await box.waitFor()
    await page.mouse.move(1,1)
    await page.evaluate(()=>document.fonts.ready)
    await box.scrollIntoViewIfNeeded()
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))
    const bounds=await box.boundingBox()
    const marks=[]
    for(const pin of pins){
      await pin.waitFor()
      const b=await pin.boundingBox()
      marks.push([b.x-bounds.x,b.y-bounds.y,b.width,b.height].map(Math.round))
    }
    // Chromium rounds a fractional crop outwards. Use the PNG dimensions at 2x.
    const png=await box.screenshot({path:path.join(out,id+'.png'),animations:'disabled'})
    screens[id]={width:png.readUInt32BE(16)/2,height:png.readUInt32BE(20)/2,marks}
  }
  try{
    await page.goto('/')
    await loc('#username').selectOption('nurse')
    await shot('access',loc('.welcome-form'),loc('#username'),button('Sign in'))
    await button('Sign in').click()
    const first=page.getByRole('link',{name:mri.id,exact:true})
    await first.waitFor()
    await shot('workbench',loc('main'))
    await shot('find',loc('.queue-panel'),button('Available to review'),page.getByPlaceholder('Find a case or service'),first)
    await button('Help').click()
    await shot('keys',loc('dialog[open]'))
    await button('Close help').click()
    await first.click()
    await loc('#overview-title').waitFor()
    await button('Assign to me').waitFor()
    await page.setViewportSize({width:780,height:1040})
    await shot('owner',region('Case assignment'),button('Assign to me'))
    await button('Assign to me').click()
    await button('Unassign').waitFor()
    await shot('tabs',loc('.tab-row'),button('Overview'),button('Policy & evidence'))
    await page.setViewportSize({width:1320,height:1040})
    await shot('times',panel('Case overview'))
    await shot('excerpt',region('Clinical summary'),button(/Source · p/))
    await shot('recommendation',loc('.recommendation'),button(/Review flagged/),button(/Review all/))
    await button('Policy & evidence').click()
    await button(/All 3/).click()
    await shot('rules',panel('Policy criteria'),button('View policy'),button(/Needs attention/),button(/Evidence · p/).first())
    await button(/Needs attention/).click()
    await shot('gap',panel('Policy criteria'),button(/All 3/))
    await button('Documents').click()
    await shot('files',panel('Case documents'),page.getByRole('link',{name:/Open masked PDF/}))
    await button('Copilot').click()
    await loc('#question').fill('What is missing for this lumbar MRI?')
    await shot('question',loc('.copilot form'),loc('#question'),button('Ask copilot'))
    await button('Ask copilot').click()
    await shot('reply',loc('.exchange'),button(/Open citation/))
    await button('Close Copilot').click()
    await button('Reviewer Notes').click()
    await loc('#reviewer-note').fill('Check whether the care summary arrived separately before contacting the provider.')
    await shot('note',region('Reviewer Notes'),loc('#reviewer-note'),button('Add note'))
    await button('Add note').click()
    await region('Reviewer Notes').locator('li').waitFor()
    await button('Overview').click()
    await button(/Create draft/).click()
    await loc('#request-message').fill('Please attach the conservative care summary for this MRI request so we can verify the treatment history.')
    await loc('#request-due').fill('2026-12-17T08:00')
    await page.getByLabel('Require a new PDF').check()
    await shot('request',region('Information request draft'),loc('#request-message'),loc('#request-due'),button('Save draft'),button('Send information request'))
    await open(clear)
    await shot('eligible',panel('Nurse approval'),button('Approve'))
    await button('Approve').click()
    await shot('verify',loc('dialog[open]'),button('Back to editing'),button('Confirm approval'))
    await button('Back to editing').click()
    account='physician'
    await page.setViewportSize({width:710,height:1040})
    await open(change)
    await shot('edition',region('Policy version changed'),button('Re-analyze case'))
    await page.setViewportSize({width:1320,height:1040})
    account='second-physician'
    await open(second)
    await loc('#outcome').selectOption('approved')
    await loc('#decision-reason').fill('I verified the MRI order, treatment history and attached care summary.')
    await shot('signature',panel('Second reviewer decision'),loc('#outcome'),loc('#decision-reason'),button('Record decision'))
    await button('Record decision').click()
    await button('Confirm approval').click()
    await loc('.human-review').getByText('Final decision',{exact:false}).waitFor()
    await button('History').click()
    await shot('signed',panel('Case history'))
    await shot('final-status',loc('.human-review'))
    assert.deepEqual(errors,[])
    fs.writeFileSync(path.join(out,'screens.json'),JSON.stringify(screens,null,2)+'\n')
  } catch(e) {
    console.error((await loc('body').innerText()).slice(0,1400),errors)
    throw e
  }
}
;(async()=>{
  const browser=await chromium.launch({channel:'chromium'})
  try{await capture(browser)}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
