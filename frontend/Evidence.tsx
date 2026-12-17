import {useState} from 'react'
import {api,categories,type RecordDetail} from './api'

export {Evidence,Example,Events} from './Timeline'

export function Resident({data,update}:{data:RecordDetail,update:(value:RecordDetail)=>void}){
  const token=data.mine?'':localStorage.getItem(data.ref)
  const [mode,setMode]=useState('')
  const [message,setMessage]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const pending=data.status==='Repair Completed'
  const verified=data.status==='Verified'
  async function submit(action:string,fields:Record<string,unknown>={}){
    if(token===null||busy)return
    setBusy(true);setError('');setMessage('')
    const id=crypto.randomUUID()
    const body={action,version:data.events.length,
      ...action==='different'?{new_report:{...fields,request_id:id}}:
        action==='returned'?{child_id:id,same_defect:fields.same==='on'}:fields}
    try{
      const result=await api<{record:RecordDetail,created:string|null}>('reports/'+data.ref+'/observe',token,body)
      update(result.record);setMode('')
      if(result.created){
        if(!data.mine)localStorage.setItem(result.created,id)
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
    {message&&<p className="notice" role="status">{message}</p>}
    {error&&<p role="alert">{error}</p>}
    {(pending||verified)&&!data.linked&&<fieldset disabled={busy} className="observations">
      <h2>{pending?'Verify the repair':'Record a condition check'}</h2>
      {token===null?<p>Read only. Restore reporter access to record a check.</p>:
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
