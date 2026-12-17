import {useEffect,useState} from 'react'
import {api,ApiError,categories,type User,type RecordDetail} from './api'
import type {WorkspaceState} from './Workspace'
import {Photo,Position,type Coordinates} from './Attachments'

type Answer={intent:string,source:string,message:string,category?:string,street?:string,landmark?:string,description?:string,missing?:string[],ref?:string,status?:string,lifetime?:RecordDetail['lifetime'],reasons?:string[]}
type Draft={request_id:string,category:string,street:string,landmark:string,description:string,photo?:string,position?:Coordinates}
const prompts=['Help me report a pothole','Track a complaint','Explain repair lifetime','Explain an inspection flag']

export default function Copilot({state}:{state:WorkspaceState}){
  const [question,setQuestion]=useState('')
  const [answer,setAnswer]=useState<Answer>()
  const [draft,setDraft]=useState<Draft>()
  const [confirm,setConfirm]=useState(false)
  const [ref,setRef]=useState('')
  const [status,setStatus]=useState<{available:boolean,busy:boolean}>({available:false,busy:false})
  const [loading,setLoading]=useState(false)
  const [error,setError]=useState('')
  const user=state.user
  useEffect(()=>{let active=true
    const check=()=>api<{available:boolean,busy:boolean}>('copilot/status').then(v=>{if(active)setStatus(v)}).catch(()=>{if(active)setStatus({available:false,busy:false})})
    check();const timer=setInterval(check,5000)
    return ()=>{active=false;clearInterval(timer)}
  },[])
  function editDraft(fields:Partial<Draft>){
    setError('')
    setDraft(current=>current?{...current,...fields,request_id:crypto.randomUUID()}:current)
  }
  async function ask(text=question,mode='auto'){
    setQuestion(text);setAnswer(undefined);setDraft(undefined);setConfirm(false);setRef('');setError('');setLoading(true)
    const match=text.match(/FT-[0-9a-f]{20}/i)?.[0]?.toUpperCase()
    const key=match&&!user?localStorage.getItem(match)||'':''
    try{
      const result=await api<Answer>('copilot/ask',key,{text,mode},{},75000)
      setAnswer(result)
      if(result.intent==='prepare'&&!result.missing?.length)
        setDraft({request_id:crypto.randomUUID(),category:result.category!,street:result.street!,landmark:result.landmark!,description:result.description!})
    }catch(e){
      setError(e instanceof ApiError&&e.status===429?(e.message+' Manual reporting remains available.'):
        (e as Error).message+' Manual reporting remains available.')
    }finally{setLoading(false)}
  }
  async function submit(){
    if(!draft||!confirm||!user||user.role!=='resident'||loading)return
    setLoading(true);setError('')
    try{
      const {position,...fields}=draft
      const report={...fields,...position}
      const result=await api<RecordDetail>('copilot/confirm','',{confirmed:true,report},
        {'X-Reporter':user.name},10000)
      setRef(result.ref);setDraft(undefined);setConfirm(false);setAnswer(undefined);state.refresh()
    }catch(e){setError((e as Error).message)}
    finally{setLoading(false)}
  }
  return <section className="copilot">
    <small>Local civic copilot</small><h1>What can I help with?</h1>
    <p>English, हिंदी और Hinglish · Your text goes only to the local model.</p>
    <div className={'copilotstatus'+(status.available?'':' copilotoffline')} role="status">
      <span>{loading?'Processing':status.available?'Local model ready':'AI reporting is offline. Start Ollama and the qwen3:1.7b model to use Copilot reporting.'}</span>
      {status.busy&&<span>Another request is running</span>}
    </div>
    <div className="suggestions">{prompts.map((p,i)=><button key={p} className="outlineBtn" disabled={loading||(!status.available&&i===0)}
      onClick={()=>ask(p,['prepare','track','durability','inspection'][i])}>{p}</button>)}</div>
    <form onSubmit={e=>{e.preventDefault();ask()}}>
      <label htmlFor="copilot-question">Ask about a local civic issue or enter one complete complaint reference</label>
      <textarea id="copilot-question" value={question} onChange={e=>setQuestion(e.target.value)} maxLength={500}
        placeholder="Describe the issue in English, Hindi or Hinglish." required/>
      <button disabled={loading||!question.trim()||(!status.available&&!/FT-[0-9a-f]{20}/i.test(question))}>
        {loading?'Working…':'Ask FixTrace'}
      </button>
      {!status.available&&<a className="jump" href={user?.role==='resident'?'#report':'#account'}>{user?.role==='resident'?'Local model unavailable · Open manual report form →':'Sign in to report an issue →'}</a>}
    </form>
    {error&&<div role="alert" className="flag">{error}<a className="jump" href={user?.role==='resident'?'#report':'#account'}>{user?.role==='resident'?'Use the manual form':'Sign in to report an issue'}</a></div>}
    {ref&&<div className="notice" role="status">
      <strong>Report submitted</strong>
      <code>{ref}</code>
      <a className="jump" href={'#track/'+ref+'?new'}>View live tracking →</a>
    </div>}
    {answer&&<article className="copilotanswer">
      <b>{answer.intent==='prepare'?'Complaint draft':answer.intent==='clarify'?'One more detail':answer.intent==='unsupported'?'Unsupported request':'FixTrace records'}</b>
      <p>{answer.message}</p>
      {answer.intent==='prepare'&&answer.missing?.length?<p>Still needed: {answer.missing.join(', ')}</p>:null}
      {answer.intent==='prepare'&&draft&&<div className="preview">
        <label>Category<select value={draft.category} onChange={e=>editDraft({category:e.target.value})}>
          {categories.map(c=><option key={c}>{c}</option>)}</select></label>
        <label>Street or locality<input value={draft.street} onChange={e=>editDraft({street:e.target.value})}/></label>
        <label>Nearby landmark<input value={draft.landmark} onChange={e=>editDraft({landmark:e.target.value})}/></label>
        <label>Description<textarea value={draft.description} onChange={e=>editDraft({description:e.target.value})}/></label>
        <Position value={draft.position} change={position=>editDraft({position})}/>
        <Photo value={draft.photo} change={photo=>editDraft({photo})}/>
        {user?.role==='resident'?<><label className="confirm-check"><input className="same" type="checkbox" checked={confirm} onChange={e=>setConfirm(e.target.checked)}/>I reviewed this report and want to submit it.</label>
          <button disabled={!confirm||loading} onClick={submit}>Confirm and submit complaint</button></>:
          <p>Sign in as a resident to confirm and submit. No report has been created.</p>}
      </div>}
      {answer.ref&&<a className="entry" href={'#track/'+answer.ref}>
        {answer.ref} · {answer.category} · {answer.status} · View tracking
      </a>}
      {answer.intent==='durability'&&<EvidenceResult answer={answer}/>}
      {answer.intent==='inspection'&&answer.reasons?.map(reason=><p key={reason}>• {reason}</p>)}
    </article>}
    {!user&&<p className="flag">Sign in as a resident before submitting. You can still read a public complaint reference.</p>}
  </section>
}

function EvidenceResult({answer}:{answer:Answer}){
  const bounds=answer.lifetime?.bounds
  if(bounds)return <p>Calculated from actual observations: {bounds.every(n=>n%86400===0)?<>{bounds[0]/86400} &lt; T ≤ {bounds[1]/86400} days. Width {bounds[2]/86400} days. This is greater than {bounds[0].toLocaleString('en-US')} seconds and at most {bounds[1].toLocaleString('en-US')} seconds.</>:<>{bounds[0]} &lt; T ≤ {bounds[1]} seconds. Width {bounds[2]} seconds.</>} Exact deterioration time is unknown.</p>
  return <p>No measured failure interval is available. {answer.message} Silence does not confirm the repair remains intact.</p>
}
