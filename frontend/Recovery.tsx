import {useState} from 'react'
import {api} from './api'

export default function Recovery({refId,mine}:{refId:string,mine?:boolean}){
  const owner=mine?'':localStorage.getItem(refId)
  const [code,setCode]=useState('')
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  async function generate(){
    if(owner===null||busy)return
    setBusy(true);setError('');setCode('')
    try{
      const result=await api<{code:string}>('reports/'+refId+'/recovery',owner,{})
      setCode(result.code)
    }catch(e){setError((e as Error).message)}
    finally{setBusy(false)}
  }
  return <details className="access" onToggle={e=>{if(!e.currentTarget.open)setCode('')}}>
    <summary>{owner!==null?'Add another browser':'Restore reporter access'}</summary>
    {owner!==null?<><p>Create a private code for this report. It works once for 15 minutes. Creating another replaces it. Keep it separate from the public link.</p>
      <button disabled={busy} onClick={generate}>Generate private code</button>
      {code&&<label>One-time code<input readOnly value={code} onFocus={e=>e.target.select()}/></label>}
    </>:<form onSubmit={async e=>{
      e.preventDefault()
      const form=e.currentTarget
      const secret=String(new FormData(form).get('secret')).trim()
      const credential=crypto.randomUUID()
      setBusy(true);setError('')
      try{
        await api('reports/'+refId+'/recover',secret,{credential})
        localStorage.setItem(refId,credential)
        location.reload()
      }catch(err){setError((err as Error).message);form.reset()}
      finally{setBusy(false)}
    }}>
      <p>Open this report in an authorised browser and choose “Add another browser”.</p>
      <label>Private recovery code<input type="password" name="secret" autoComplete="off" required maxLength={64}/></label>
      <button disabled={busy}>Restore access</button>
    </form>}
    {error&&<p role="alert">{error}</p>}
  </details>
}
