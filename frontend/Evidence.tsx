import {useEffect,useState} from 'react'
import {api,categories,type RecordDetail,type History} from './api'

function date(value:string|null){
  return value?new Date(value).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST':'Unknown'
}

export function Evidence({history}:{history:History}){
  const {repair,intact,damage,bounds}=history.lifetime
  const days=bounds?.every(n=>n%86400===0)
  const values=bounds?.map(n=>days?n/86400:n)
  const unit=days?'days':'seconds'
  return <article className="evidence">
    <small>Repair lifetime</small>
    {values&&<>
      <h2>{values[0]} &lt; T ≤ {values[1]} {unit}</h2>
      <p>Interval width · {values[2]} {unit}</p>
      <div className="rail" aria-hidden="true">
        <div style={{left:(100*values[0]/values[1])+'%'}}/>
      </div>
    </>}
    <dl>{[['Repair completed',repair],['Last observed intact',intact],['First observed damaged',damage]].map(([label,value])=>
      <div key={label}><dt>{label}</dt><dd>{date(value)}</dd></div>)}</dl>
    {values?<><p>T is elapsed time from reported completion to deterioration. Amber shows the possible failure window.</p>
      <p className="flag">Exact failure time unknown. Engineering inspection recommended.</p></>:
      <p>Lifetime unknown. {intact?'No damage observation recorded.':'No confirmed intact observation.'} Current condition cannot be inferred from silence.</p>}
  </article>
}

export function Example(){
  const [history,setHistory]=useState<History>()
  const [error,setError]=useState('')
  useEffect(()=>{api<History>('example').then(setHistory).catch(e=>setError(e.message))},[])
  return <section className="mx-auto max-w-2xl">
    <small>Synthetic historical example · December 2026</small>
    <h1>How long did the repair last?</h1>
    <p>Illustrative observations only. This example is separate from the live queue.</p>
    {history?<><Evidence history={history}/>
      <ol>{history.events.map(event=><li key={event.status}><b>{event.status}</b><time>{date(event.at)}</time>{event.note}</li>)}</ol>
    </>:<p>{error||'Loading example…'}</p>}
    <a className="jump" href="#report">Back to reporting</a>
  </section>
}

export function Resident({data,update}:{data:RecordDetail,update:(value:RecordDetail)=>void}){
  const token=localStorage.getItem(data.ref)
  const [mode,setMode]=useState('')
  const [message,setMessage]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const pending=data.status==='Repair Completed'
  const verified=data.status==='Verified'
  async function submit(action:string,fields:Record<string,unknown>={}){
    if(!token||busy)return
    setBusy(true);setError('');setMessage('')
    const id=crypto.randomUUID()
    const body={action,version:data.events.length,
      ...action==='different'?{new_report:{...fields,request_id:id}}:
        action==='returned'?{child_id:id,same_defect:fields.same==='on'}:fields}
    try{
      const result=await api<{record:RecordDetail,created:string|null}>('reports/'+data.ref+'/observe',token,body)
      update(result.record);setMode('')
      if(result.created){
        localStorage.setItem(result.created,id)
        if(action==='different')location.hash='track/'+result.created+'?new'
      }
      setMessage(action==='unchecked'?'Still awaiting your check.':'Observation saved.')
    }catch(e){setError((e as Error).message)}
    finally{setBusy(false)}
  }
  return <>
    {(data.previous||data.linked)&&<div className="flag mb-5">
      <b>Recurring defect · Engineering review recommended</b>
      {data.previous&&<a className="jump" href={'#track/'+data.previous}>Previous complaint · {data.previous}</a>}
      {data.linked&&<a className="jump" href={'#track/'+data.linked}>Linked complaint · {data.linked}</a>}
    </div>}
    {message&&<p role="status">{message}</p>}
    {error&&<p role="alert">{error}</p>}
    {(pending||verified)&&!data.linked&&<fieldset disabled={busy} className="observations">
      <h2>{pending?'Verify the repair':'Record a condition check'}</h2>
      {!token?<p>Read only. Use the browser that submitted this complaint to record a check.</p>:
      !mode?<div className="flex flex-wrap gap-2">
        {pending?<><button onClick={()=>submit('confirm')}>Repair confirmed</button>
          <button className="outlineBtn" onClick={()=>setMode('dispute')}>Problem still exists</button>
          <button className="outlineBtn" onClick={()=>submit('unchecked')}>I haven't checked yet</button></>:
        <><button onClick={()=>submit('intact')}>Repair still intact</button>
          <button className="outlineBtn" onClick={()=>setMode('returned')}>Problem returned</button>
          <button className="outlineBtn" onClick={()=>setMode('different')}>Different nearby problem</button></>}
      </div>:<form onSubmit={e=>{e.preventDefault();submit(mode,Object.fromEntries(new FormData(e.currentTarget)))}}>
        {mode==='dispute'?<label>Reason for reopening<textarea name="reason" minLength={3} maxLength={500} required/></label>:
        mode==='returned'?<label className="flex gap-3"><input className="same" type="checkbox" name="same" required/>I confirm this is the same defect at the original repair site.</label>:
        <><p>This will create an independent complaint.</p>
          <label>Issue category<select name="category">{categories.map(c=><option key={c}>{c}</option>)}</select></label>
          <label>Street or locality<input name="street" defaultValue={data.street} required minLength={2} maxLength={120}/></label>
          <label>Nearby landmark<input name="landmark" required minLength={2} maxLength={120}/></label>
          <label>Description<textarea name="description" required minLength={5} maxLength={800}/></label></>}
        <div className="flex gap-2 flex-wrap"><button>{mode==='dispute'?'Reopen complaint':mode==='returned'?'Create linked complaint':'Submit independent report'}</button>
          <button className="outlineBtn" type="button" onClick={()=>setMode('')}>Cancel</button></div>
      </form>}
    </fieldset>}
  </>
}
