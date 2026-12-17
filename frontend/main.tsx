import {useEffect,useState,useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {MapPinCheck,ArrowRight,Copy,RefreshCw,HardHat,Search,Check,Construction,Trash2,Lightbulb,Droplets,Waves,Ellipsis} from 'lucide-react'
import {api,categories,stages,nextAction,type RecordDetail} from './api'
import Recovery from './Recovery'
import Officer from './Officer'
import {Evidence,Example,Events,Resident} from './Evidence'
import './style.css'
import './step06.css'
import {Account,useWorkspace} from './Workspace'
import {Photo,Position,type Coordinates} from './Attachments'
import './workspace.css'
import './analytics.css'
import {useWebMcpTools,WebMcpStatus} from './webmcp'

function Lookup(){
  return <form onSubmit={e=>{
    e.preventDefault()
    const ref=String(new FormData(e.currentTarget).get('ref')).trim().toUpperCase()
    location.hash='track/'+encodeURIComponent(ref)
  }}>
    <h2>Track a report</h2>
    <label>Complaint reference<input name="ref" required pattern="[Ff][Tt]-[a-fA-F0-9]{20}" title="FT- followed by 20 letters A–F or digits" placeholder="FT-…" /></label>
    <button className="outlineBtn w-full"><Search/>Track report</button>
  </form>
}

type Draft={request_id:string,category:string,street:string,landmark:string,description:string,
  position?:Coordinates,photo?:string,pending?:boolean}

function Report({owner,refresh}:{owner:string,refresh:()=>void}){
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const storage='draft:'+owner
  const [draft,setDraft]=useState<Draft>(()=>JSON.parse(sessionStorage.getItem(storage)||'null')||
    {request_id:crypto.randomUUID(),category:categories[0],street:'',landmark:'',description:''})
  const currentDraft=useRef(draft)
  useEffect(()=>{
    const sync=()=>{
      const next=JSON.parse(sessionStorage.getItem(storage)||'null')||
        {request_id:crypto.randomUUID(),category:categories[0],street:'',landmark:'',description:''}
      currentDraft.current=next
      setDraft(next)
      setError('')
    }
    window.addEventListener('fixtrace:draft',sync)
    return ()=>window.removeEventListener('fixtrace:draft',sync)
  },[storage])
  function save(next:Draft){
    currentDraft.current=next
    setDraft(next)
    try{sessionStorage.setItem(storage,JSON.stringify(next))}
    catch{setError('Browser storage is full. Keep this page open or remove the photo.')}
  }
  function edit(fields:Partial<Draft>){
    setError('')
    save({...currentDraft.current,...fields,request_id:crypto.randomUUID(),pending:false})
  }
  return <div className="layout">
    <section><small>Resident services</small><h1>Report an issue</h1>
    <form onSubmit={async e=>{
      e.preventDefault()
      if(busy)return
      const {position,pending,...data}=draft
      save({...draft,pending:true})
      setBusy(true)
      try{
        const record=await api<RecordDetail>('reports','',{...data,...position},{'X-Reporter':owner})
        if(owner==='-')localStorage.setItem(record.ref,draft.request_id)
        sessionStorage.removeItem(storage)
        refresh()
        location.hash='track/'+record.ref+'?new'
      }catch(err){setError((err as Error).message);setBusy(false)}
    }}>
      <fieldset disabled={busy}><legend>Issue category</legend>
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">{categories.map((name,i)=>{
        const Icon=[Construction,Trash2,Lightbulb,Droplets,Waves,Ellipsis][i]
        return <label className="choice" key={name}><input type="radio" name="category" value={name} required checked={name===draft.category} onChange={()=>edit({category:name})}/><Icon/>{name}</label>
      })}</div>
      <div className="grid sm:grid-cols-2 gap-x-4">
        <label>Street or locality<input name="street" value={draft.street} onChange={e=>edit({street:e.target.value})} placeholder="e.g. Station Road" required minLength={2} maxLength={120}/></label>
        <label>Nearby landmark<input name="landmark" value={draft.landmark} onChange={e=>edit({landmark:e.target.value})} placeholder="e.g. Main college gate" required minLength={2} maxLength={120}/></label>
      </div>
      <p className="privacy-reminder">Keep personal details out of public text.</p>
      <label>Description<textarea name="description" value={draft.description} onChange={e=>edit({description:e.target.value})} required minLength={5} maxLength={800} placeholder="What’s wrong? Include details that help locate the issue."/></label>
      <details className="extras"><summary>Optional location and photo</summary>
        <Position value={draft.position} change={position=>edit({position})}/>
        <Photo value={draft.photo} change={photo=>edit({photo})}/>
      </details>
      {draft.pending&&!busy&&<p className="flag" role="status">Pending submission · No confirmation yet. Retry unchanged to avoid duplicates.</p>}
      {error&&<p role="alert">{error}</p>}
      <button>{busy?'Submitting…':draft.pending?'Retry submission':'Submit report'}<ArrowRight/></button>
      </fieldset>
    </form></section>
    <aside><div className="drawing"><strong>Report it.<br/>Track it. Verify it.</strong><Street/></div><a className="featured" href="#example"><span>Explore repair timelines<br/><em>Three synthetic scenarios</em></span><ArrowRight/></a><Lookup/></aside>
  </div>
}

function Street(){
  return <svg viewBox="0 0 360 129" aria-hidden="true" fill="none" stroke="#9ad2ba" strokeWidth="1.4" strokeLinejoin="round">
    <path d="M0 83H360M0 91H360M0 112H360" strokeDasharray="14 9"/>
    <path d="M0 83V41H43V83M43 83V24H90V83M53 24V17H79V24M90 83V55H128V83M210 83V29H262V83M218 29V20H254V29M262 83V54L294 32L326 54V83M326 83V43H360"/>
    {[8,22,52,65,78,219,235,250,335,348].map(x=><path key={x} d={'M'+x+' 48v8m0 6v8'}/>)}
    <path d="M277 83V60H310V83M136 83V34Q136 24 151 24M195 83V59m0 9c-24 0 0-48 0-48s24 48 0 48M110 83V70M105 70h10M168 83v-9"/>
    <path fill="#ffbd59" stroke="none" d="M168 74Q143 46 143 33a25 25 0 1 1 50 0Q193 46 168 74"/>
    <path d="m157 33 8 8 15-17" stroke="#004b3c" strokeWidth="4"/>
  </svg>
}

function Track({refId,fresh}:{refId:string,fresh:boolean}){
  const [data,setData]=useState<RecordDetail>()
  const [error,setError]=useState('')
  const [copy,setCopy]=useState('Copy tracking link')
  const [loading,setLoading]=useState(false)
  const known=useRef(-1)
  const pending=useRef(false)
  const failures=useRef(0)
  const [last,setLast]=useState('')
  async function refresh(){
    if(pending.current)return
    pending.current=true
    setLoading(true)
    try{
      const latest=await api<RecordDetail|{unchanged:true}>('reports/'+refId+'?since='+known.current)
      if('events' in latest){
        known.current=latest.events.length
        setData(old=>old&&old.events.length>latest.events.length?old:latest)
      }
      setError('')
      failures.current=0;setLast(new Date().toLocaleTimeString())}
    catch(err){failures.current++;setError((err as Error).message)}
    finally{pending.current=false;setLoading(false)}
  }
  useEffect(()=>{
    let closed=false,timer=0
    async function poll(){
      await refresh()
      if(!closed)timer=window.setTimeout(poll,Math.min(30000,3000*2**failures.current))
    }
    poll();window.addEventListener('online',refresh)
    return ()=>{closed=true;clearTimeout(timer);window.removeEventListener('online',refresh)}
  },[])
  const link=location.href.split('?')[0]
  useEffect(()=>{
    if(copy==='Copy tracking link')return
    const timer=setTimeout(()=>setCopy('Copy tracking link'),2500)
    return ()=>clearTimeout(timer)
  },[copy])
  return <div className="layout tracking">
    {data&&<div className="summary" role="status" aria-atomic="true">
    <small>Current status</small><h2><span className={'status-pill '+statusClass(data.status)}>{data.status}</span></h2>
    <div className="track-steps" aria-label={'Report progress: '+data.status}>{stages.map((stage,i)=><span key={stage} className={stages.indexOf(data.status)>=i?'step-done':''}>{stage}</span>)}</div>
    <b>Next action</b><p>{data.linked?'Follow the new report for repair updates.':data.status==='Verified'?'Record a condition check when you inspect the site.':data.status==='Reopened'?'Officer review requested.':data.status==='Repair Completed'?'Awaiting Resident Verification':nextAction[stages.indexOf(data.status)]}</p>
    <p className="text-sm">{error?'Reconnecting':'Live'} · Last sync {last}</p>
  </div>}
    <section className="record">
    <small>{fresh?'Report submitted':'Complaint record'}</small>
    <h1>{data?.category||'Track a report'}</h1>
    <code>{refId}</code>
    <div className="flex gap-3 flex-wrap">
      <button className="outlineBtn" onClick={async()=>{
        try{await navigator.clipboard.writeText(link);setCopy('Link copied')}
        catch{window.prompt('Copy tracking link',link)}
      }}><Copy/><span aria-live="polite">{copy}</span></button>
      <button className="outlineBtn" disabled={loading} onClick={refresh}><RefreshCw/>Refresh</button>
    </div>
    {error&&<p role="alert">{error} {data?'Showing last known status.':''}</p>}
    {!data&&!error&&<p>Loading record…</p>}
    {data&&<>
      <article><b>{data.street} · {data.landmark}</b><p>{data.description}</p></article>
      <Resident data={data} update={setData}/>
      {data.lifetime.repair&&<Evidence history={data}/>}
      <h2>Maintenance record</h2>
      <Events events={data.events} linked={data.linked}/>
    </>}
    </section>
    <aside>
      {data&&<Recovery refId={data.ref} mine={data.mine}/>}
      <Lookup/>
    </aside>
  </div>
}

function App(){
  const state=useWorkspace()
  const {user,ready,offline,last}=state
  const webmcp=useWebMcpTools(ready,user)
  const [route,setRoute]=useState(location.hash)
  useEffect(()=>{const syncRoute=()=>{let hash=location.hash;if(!hash)hash='#home';if((hash==='#report'||hash==='#track'||hash.startsWith('#track/'))&&(!state.ready||state.user?.role!=='resident'))hash=state.ready?'#account':'#home';if(hash!==location.hash){location.replace(location.pathname+location.search+hash);setRoute(hash)}else setRoute(hash);window.scrollTo(0,0)};window.addEventListener('hashchange',syncRoute);syncRoute();return()=>window.removeEventListener('hashchange',syncRoute)},[state.ready,state.user])
  const refId=route.split('?')[0].split('/')[1]
  return <><header><nav><a className="brand" href={user?'#report':'#home'}><MapPinCheck/>FixTrace</a>
    {user?.role==='resident'&&<a aria-current={!route||route==='#report'} href="#report">Report</a>}
    {user?.role==='resident'&&<a aria-current={route.startsWith('#track')} href="#track">Track</a>}
    {(!user||user.role==='officer')&&<a aria-current={route==='#officer'} href="#officer"><HardHat/>Officer</a>}
    <a aria-current={route==='#account'} href="#account">{user?.role==='resident'?'My reports':'Account'}</a>
  </nav></header>
  {user&&<div className="sync"><a href="#account">{user.name} / {user.role}</a>
    <span role="status">{offline?'Reconnecting':last?'Live':'Connecting'}</span>
    <span>Last sync {last||'pending'}</span></div>}
  <main key={route}>
    {!ready?<p role="status">{offline?'Reconnecting to the local server...':'Checking session...'}</p>:
    route==='#home'?<section className="welcome"><small>Civic issue reporting</small><h1>Report it. Track it. Verify it.</h1><p>Send a local issue report, follow its progress, and review the repair record.</p><div className="welcome-actions"><a className="primary-link" href="#account">Sign in or register</a></div></section>:
    route==='#account'?<Account state={state}/>:route==='#example'?<Example/>:
    route==='#officer'?<Officer state={state}/>:route==='#track'?<section className="max-w-lg mx-auto"><Lookup/></section>:
    route.startsWith('#track/')&&refId?<Track refId={refId} fresh={route.endsWith('?new')}/>:
    user&&user.role!=='resident'?<Account state={state}/>:user?<Report owner={user.name} refresh={state.refresh}/>:<Account state={state}/>}
  </main>
  <footer><span>FixTrace · Local service. No automatic forwarding to government agencies.</span><WebMcpStatus state={webmcp}/></footer></>
}
function statusClass(status:string){return status.toLowerCase().replaceAll(' ','-')}
createRoot(document.getElementById('root')!).render(<App/>)
