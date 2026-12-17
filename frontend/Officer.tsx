import {useState,useEffect} from 'react'
import {api,categories,stages,type Complaint} from './api'
import {Account,type WorkspaceState} from './Workspace'
import {Photo} from './Attachments'

const queues:[string,(r:Complaint)=>boolean][]=[
  ['All complaints',()=>true],
  ['Awaiting verification',r=>r.status==='Repair Completed'],
  ['Disputed repairs',r=>r.status==='Reopened'],
  ['Recurring defects',r=>!!r.recurring],
  ['Engineering review required',r=>!!r.review]
]

export default function Officer({state}:{state:WorkspaceState}){
  const account=state.user?.role==='officer'?state.user:null
  const [key,setKey]=useState('')
  const [demo,setRows]=useState<Complaint[]>([])
  const rows=account?(state.snapshot?.reports||[]):demo
  const [attachment,setAttachment]=useState<{ref:string,photo:string}>()
  const [legacy,setLegacy]=useState<boolean>()
  useEffect(()=>{
    if(!state.user)api<boolean>('demo-enabled').then(setLegacy).catch(()=>setLegacy(false))
  },[state.user])
  const [selected,select]=useState('')
  const [category,setCategory]=useState('')
  const [status,setStatus]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const [filter,setFilter]=useState(0)
  const matching=rows.filter(r=>(!category||r.category===category)&&(!status||r.status===status))
  const list=matching.filter(queues[filter][1])
  const current=list.find(r=>r.ref===selected)||list[0]
  const photo=attachment&&attachment.ref===current?.ref?attachment.photo:''
  const blocked=current?.assigned&&current.assigned!==account?.name
  const next=current&&(current.status==='Reopened'?stages[1]:current.status==='Verified'?undefined:stages[stages.indexOf(current.status)+1])

  async function run(task:()=>Promise<void>){
    setBusy(true);setError('')
    try{await task()}catch(err){setError((err as Error).message)}
    finally{setBusy(false)}
  }
  function load(password:string){
    run(async()=>{
      setRows(await api<Complaint[]>('queue',password))
      setKey(password)
    })
  }
  if(!account&&state.user)return <p>This desk requires an officer account.</p>
  if(!account&&legacy===undefined)return <p>Checking staff access...</p>
  if(!account&&!legacy)return <Account state={state}/>
  return <><small>{account?'Civic operations':'Staff access'}</small><h1>Officer desk</h1>
    {error&&<p role="alert">{error}</p>}
    {!key&&!account?<form className="max-w-md" onSubmit={e=>{
      e.preventDefault()
      load(String(new FormData(e.currentTarget).get('password')).trim())
    }}>
      <a className="jump" href="#account">Use a staff account →</a>
      <p>Local demonstration only · requires an explicitly configured key and no staff accounts.</p>
      <label>Officer key<input type="password" name="password" required/></label>
      <button disabled={busy}>{busy?'Checking…':'Sign in'}</button>
    </form>:<fieldset disabled={busy} className="layout officer">
      <section><h2>Complaint queue</h2>
        <div className="filters" role="group" aria-label="Queue filters">
          {queues.map(([label,test],i)=><button key={label} aria-pressed={filter===i}
            onClick={()=>setFilter(i)}>{label} <b>{matching.filter(test).length}</b></button>)}
        </div>
        <p role="status">{list.length} shown · Counts reflect category and status filters. Groups overlap.</p>
        <div className="flex gap-2">
          <select aria-label="Category" value={category} onChange={e=>setCategory(e.target.value)}>
            <option value="">All categories</option>{categories.map(c=><option key={c}>{c}</option>)}
          </select>
          <select aria-label="Status" value={status} onChange={e=>setStatus(e.target.value)}>
            <option value="">All statuses</option>{[...stages,'Verified','Reopened'].map(c=><option key={c}>{c}</option>)}
          </select>
        </div>
        <div className="flex gap-2 mb-4">
          <button className="outlineBtn" onClick={()=>account?state.refresh():load(key)}>Refresh queue</button>
          {account?<a className="jump" href="#account">Account</a>:<button className="outlineBtn" onClick={()=>{setKey('');setRows([])}}>Sign out</button>}
        </div>
        <div className="max-h-80 overflow-auto">{list.map(r=>
          <button key={r.ref} className="row" aria-pressed={current===r} onClick={()=>{select(r.ref);setAttachment(undefined)}}>
            {r.category} · {r.street}<br/><code>{r.ref}</code><br/><span className={'status-pill '+r.status.toLowerCase().replaceAll(' ','-')}>{r.status}</span>{!!r.review&&' · Engineering review'}
          </button>)}
          {!current&&<p>No complaints to show.</p>}
        </div>
      </section>
      {current&&<aside className="p-6" key={current.ref+current.status}>
        <small>Selected report</small><h2>{current.category}</h2><span className={'status-pill '+current.status.toLowerCase().replaceAll(' ','-')}>{current.status}</span>
        <code>{current.ref}</code>
        {!!current.review&&<p className="flag">Engineering review required. The same defect was reported after a verified repair. Inspect the site to identify why damage returned.</p>}
        <a className="jump" href={'#track/'+current.ref}>View repair history</a>
        <p>{current.street} · {current.landmark}</p><p>{current.description}</p>
        {account&&<>
          <p><b>Responsible officer</b> · {current.assigned||'Unassigned'}</p>
          <p>Latest update · {current.latest}</p>
          {current.latitude!=null&&<p>Private coordinates · {current.latitude}, {current.longitude}</p>}
          {current.photo&&<figure><figcaption>Resident photo</figcaption><img src={'/api/photos/'+current.photo} alt="Resident evidence"/></figure>}
          {current.completion&&<figure><figcaption>Last completion photo</figcaption><img src={'/api/photos/'+current.completion} alt="Completion evidence"/></figure>}
        </>}
        {blocked?<p>Only the assigned officer can update this record.</p>:next?<form onFocus={()=>select(current.ref)} onSubmit={e=>{
          e.preventDefault()
          const form=e.currentTarget
          const note=new FormData(form).get('note')
          const action=(e.nativeEvent as SubmitEvent).submitter?.getAttribute('value')||next
          run(async()=>{
            const updated=await api<Complaint>('reports/'+current.ref+'/status',key,
              {note,status:action,photo:action==='Repair Completed'?photo:undefined})
            form.reset();setAttachment(undefined)
            if(account){select(current.ref);state.refresh();return}
            setRows(rows.map(r=>r.ref===updated.ref?{...r,...updated}:r))
          })
        }}>
          <label>Work note (visible to resident)<textarea name="note" required minLength={3} maxLength={500}/></label>
          {account&&next==='Repair Completed'&&<Photo value={photo} change={value=>setAttachment({ref:current.ref,photo:value})}/>}
          <button value={next}>{busy?'Saving…':account&&!current.assigned?'Accept and move to '+next:'Move to '+next}</button>
          {account&&['Acknowledged','In Progress'].includes(current.status)&&
            <button className="outlineBtn" value="Progress note">Save progress note</button>}
        </form>:<p>Completion recorded by officer.</p>}
      </aside>}
    </fieldset>}
  </>
}

