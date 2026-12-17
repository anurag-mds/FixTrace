import {useState} from 'react'
import {api,categories,stages,type Complaint} from './api'

export default function Officer(){
  const [key,setKey]=useState('')
  const [rows,setRows]=useState<Complaint[]>([])
  const [selected,select]=useState('')
  const [category,setCategory]=useState('')
  const [status,setStatus]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  const list=rows.filter(r=>(!category||r.category===category)&&(!status||r.status===status))
  const current=list.find(r=>r.ref===selected)||list[0]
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
  return <><small>Demonstration environment</small><h1>Officer desk</h1>
    {error&&<p role="alert">{error}</p>}
    {!key?<form className="max-w-md" onSubmit={e=>{
      e.preventDefault()
      load(String(new FormData(e.currentTarget).get('password')).trim())
    }}>
      <label>Officer key<input type="password" name="password" required/></label>
      <button disabled={busy}>{busy?'Checking…':'Sign in'}</button>
    </form>:<fieldset disabled={busy} className="layout officer">
      <section><h2>Complaint queue</h2>
        <div className="flex gap-2">
          <select aria-label="Category" value={category} onChange={e=>setCategory(e.target.value)}>
            <option value="">All categories</option>{categories.map(c=><option key={c}>{c}</option>)}
          </select>
          <select aria-label="Status" value={status} onChange={e=>setStatus(e.target.value)}>
            <option value="">All statuses</option>{[...stages,'Verified','Reopened'].map(c=><option key={c}>{c}</option>)}
          </select>
        </div>
        <div className="flex gap-2 mb-4">
          <button className="outlineBtn" onClick={()=>load(key)}>Refresh queue</button>
          <button className="outlineBtn" onClick={()=>{setKey('');setRows([])}}>Sign out</button>
        </div>
        <div className="max-h-80 overflow-auto">{list.map(r=>
          <button key={r.ref} className="row" aria-pressed={current===r} onClick={()=>select(r.ref)}>
            {r.category} · {r.street}<br/><code>{r.ref}</code><br/>{r.status}{!!r.review&&' · Engineering review'}
          </button>)}
          {!current&&<p>No complaints to show.</p>}
        </div>
      </section>
      {current&&<aside className="p-6" key={current.ref+current.status}>
        <small>{current.status}</small><h2>{current.category}</h2>
        <code>{current.ref}</code>
        {!!current.review&&<p className="flag">Recurring defect · Engineering review recommended</p>}
        <a className="jump" href={'#track/'+current.ref}>View repair history</a>
        <p>{current.street} · {current.landmark}</p><p>{current.description}</p>
        {next?<form onSubmit={e=>{
          e.preventDefault()
          const note=new FormData(e.currentTarget).get('note')
          run(async()=>{
            const updated=await api<Complaint>('reports/'+current.ref+'/status',key,{note,status:next})
            setRows(rows.map(r=>r.ref===updated.ref?updated:r))
          })
        }}>
          <label>Work note (visible to resident)<textarea name="note" required minLength={3} maxLength={500}/></label>
          <button>{busy?'Saving…':'Move to '+next}</button>
        </form>:<p>Completion recorded by officer.</p>}
      </aside>}
    </fieldset>}
  </>
}

