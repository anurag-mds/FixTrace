import {useEffect,useRef,useState} from 'react'
import Analytics from './Analytics'
import {api,ApiError,type User,type Complaint} from './api'

type Notification={id:number,ref:string,status:string,note:string,at:string}
type Snapshot={
  user:User,version:number,reports:Complaint[],notifications:Notification[],
  officers:{name:string,active:number}[],metrics:Record<string,number>,
  activity:{id:number,actor:string,action:string,target:string,at:string}[]
}

export function useWorkspace(){
  const [user,setUser]=useState<User|null>(null)
  const [ready,setReady]=useState(false)
  const [snapshot,setSnapshot]=useState<Snapshot>()
  const [last,setLast]=useState('')
  const [offline,setOffline]=useState(false)
  const [revision,tick]=useState(0)
  const version=useRef(-1)
  useEffect(()=>{
    let closed=false,timer=0,failures=0
    async function poll(){
      try{
        if(!ready){
          const session=await api<User|null>('session')
          if(!closed){setUser(session);setReady(true);setOffline(false)}
          return
        }
        if(!user)return
        const result=await api<Snapshot>('workspace?since='+version.current)
        if(closed)return
        if(result.user.name!==user.name){location.reload();return}
        if(result.reports){setSnapshot(result);version.current=result.version}
        setLast(new Date().toLocaleTimeString());setOffline(false);failures=0
      }catch(e){
        if(closed)return
        if(e instanceof ApiError&&[401,403].includes(e.status)){
          setSnapshot(undefined);setUser(null);setReady(true);version.current=-1
          location.hash='account'
          return
        }
        failures++;setOffline(true)
      }
      if(!closed)timer=window.setTimeout(poll,Math.min(30000,2500*2**failures))
    }
    poll()
    const reconnect=()=>tick(v=>v+1)
    window.addEventListener('online',reconnect)
    return ()=>{closed=true;clearTimeout(timer);window.removeEventListener('online',reconnect)}
  },[ready,user,revision])
  return {user,snapshot,ready,offline,last,refresh:()=>tick(v=>v+1)}
}
export type WorkspaceState=ReturnType<typeof useWorkspace>

export function Credentials({button,submit}:{button:string,submit:(data:object)=>Promise<void>}){
  const [busy,setBusy]=useState(false)
  const [message,setMessage]=useState('')
  return <form onSubmit={async e=>{
    e.preventDefault()
    const form=e.currentTarget
    setBusy(true);setMessage('')
    try{await submit(Object.fromEntries(new FormData(form)));form.reset()}
    catch(e){setMessage((e as Error).message)}
    finally{setBusy(false)}
  }}>
    <label>Username<input name="name" required pattern="[a-zA-Z][a-zA-Z0-9_.\-]{2,39}" title="Start with a letter. Use 3–40 letters, digits, dots, underscores or dashes." autoComplete="username"/></label>
    <label>Password<input type="password" name="password" required minLength={12} maxLength={128} autoComplete={button==='Sign in'?'current-password':'new-password'}/></label>
    <p className="text-sm">Use at least 12 characters.</p>
    {message&&<p role="alert">{message}</p>}
    <button disabled={busy}>{busy?'Please wait…':button}</button>
  </form>
}

export function Account({state}:{state:WorkspaceState}){
  const [register,setRegister]=useState(false)
  const [error,setError]=useState('')
  const {user,snapshot,refresh}=state
  if(!user)return <section className="account">
    <small>FixTrace account</small><h1>{register?'Join as a resident':'Sign in'}</h1>
    <p>{register?'New accounts can report issues and track their own repair history.':'Use your resident, officer or administrator account.'}</p>
    <Credentials key={String(register)} button={register?'Register':'Sign in'} submit={async data=>{
      const account=await api<User>(register?'register':'login','',data)
      location.hash=account.role==='officer'?'officer':'account'
      location.reload()
    }}/>
    <button className="outlineBtn" onClick={()=>setRegister(!register)}>{register?'Back to sign in':'Register as resident'}</button>
  </section>
  return <>
    <div className="userbar"><div><small>{user.role}</small><h1>{user.name}</h1></div>
      <button className="outlineBtn" onClick={async()=>{
        try{
          await api('logout','',{})
          sessionStorage.removeItem('draft:'+user.name)
          location.reload()
        }catch{setError('Sign out failed. Reconnect and try again.')}
      }}>Sign out</button></div>
    {error&&<p role="alert">{error}</p>}
    {!snapshot?<p>Connecting to workspace…</p>:user.role==='administrator'?<Admin data={snapshot} refresh={refresh}/>:
    user.role==='officer'?<a className="jump" href="#officer">Open officer desk →</a>:<div className="layout">
      <section><h2>My complaints</h2>
        <a className="jump mb-4" href="#report">Report an issue →</a>
        <Reports rows={snapshot.reports}/>
      </section>
      <aside className="p-5"><h2>Status notifications</h2>
        <div aria-live="polite" aria-relevant="additions">
          {!snapshot.notifications.length&&<p>No officer updates yet.</p>}
          {snapshot.notifications.map(n=><a className="entry" key={n.id} href={'#track/'+n.ref}>
            <b>{n.status}</b><time>{new Date(n.at).toLocaleString()}</time>{n.note}<code>{n.ref}</code>
          </a>)}
        </div>
      </aside>
    </div>}
  </>
}

function Reports({rows}:{rows:Complaint[]}){
  return <>{!rows.length&&<p>No complaints here yet.</p>}
    {rows.map(r=><a className="entry" key={r.ref} href={'#track/'+r.ref}>
      <strong>{r.category} · {r.status}</strong><p>{r.street||r.assigned||'Unassigned'}</p>
      <time>{new Date(r.created).toLocaleString()}</time><code>{r.ref}</code>
    </a>)}</>
}

function Admin({data,refresh}:{data:Snapshot,refresh:()=>void}){
  const [message,setMessage]=useState('')
  const [analytics,show]=useState(false)
  if(analytics)return <>
    <button className="outlineBtn mb-5" onClick={()=>show(false)}>← Back to operations</button>
    <Analytics version={data.version}/>
  </>
  return <>
    <button className="mb-5" onClick={()=>show(true)}>Infrastructure analytics →</button>
    <section className="metrics">{Object.entries(data.metrics).map(([name,value])=>
      <div key={name}><b>{value}</b>{name==='awaiting'?'Awaiting verification':name}</div>)}</section>
    <div className="layout">
      <section><h2>Unresolved complaints ({data.reports.length})</h2>
        <Reports rows={data.reports}/>
        <h2 className="mt-6">Recent activity</h2>
        {data.activity.map(a=><div className="entry" key={a.id}>
          <time>{new Date(a.at).toLocaleString()}</time>{a.actor} · {a.action} · {a.target}
        </div>)}
      </section>
      <aside className="p-5"><h2>Officer access</h2>
        {data.officers.map(o=><div className="userbar" key={o.name}>
          <b>{o.name}</b><button aria-label={(o.active?'Disable ':'Enable ')+o.name} className="outlineBtn" onClick={async()=>{
            try{await api('admin/officers/'+o.name,'',{active:!o.active});refresh();setMessage('Access updated.')}
            catch(e){setMessage((e as Error).message)}
          }}>{o.active?'Disable':'Enable'}</button>
        </div>)}
        <p role="status">{message}</p>
        <Credentials button="Create officer" submit={async values=>{
          await api('admin/officers','',values);setMessage('Officer created.');refresh()
        }}/>
      </aside>
    </div>
  </>
}
