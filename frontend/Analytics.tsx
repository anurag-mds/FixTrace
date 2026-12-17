import {useEffect,useState} from 'react'
import {BarChart3,FlaskConical,Settings2} from 'lucide-react'
import {api} from './api'

type Rules={radius:number,overdue:number,grace:number,repeat:number}
type Timing={seconds:number|null,n:number,missing:number}
type Repair={ref:string,attempt:number,at:string,outcome:string,bounds:number[]|null,disputed:boolean,invalid:boolean}
type Result={
  source:'live'|'synthetic',as_of:string,total:number,unresolved:number,completed:number,
  verified:number,gap:number,disputed:number,recurrences:number,
  timings:{ack:Timing,completion:Timing},
  categories:Record<string,{total:number,completed:number,unresolved:number,verified:number}>,
  repairs:Repair[],damage:number,intact:number,unknown:number,followup:number,
  located:number,groups:{x:number,y:number,count:number,categories:Record<string,number>}[],
  flags:{ref:string,status:string,category:string,reasons:string[],created:string}[],rules:Rules
}

const pct=(n:number,d:number)=>d?Number((100*n/d).toFixed(1))+'%':'—'
const date=(s:string)=>new Date(s).toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Kolkata'})
function duration(s:number|null){
  if(s===null)return '—'
  const [ratio,unit]=s>=86400?[86400,'d'] as const:s>=3600?[3600,'h'] as const:s>=60?[60,'min'] as const:[1,'s'] as const
  return Number((s/ratio).toPrecision(3))+' '+unit
}

function Metric({label,value,hint}:{label:string,value:string|number,hint:string}){
  return <div><dt>{label}</dt><dd>{value}</dd><p>{hint}</p></div>
}

function Overview({data:d}:{data:Result}){
  const n=d.repairs.length
  const time=(label:string,t:Timing)=><Metric label={label} value={duration(t.seconds)} hint={t.n+' measured · '+t.missing+' missing or invalid'}/>
  return <>
    <h2>Complaint outcomes</h2>
    <p>All {d.total} complaints through {date(d.as_of)}. Times run from submission to the first recorded milestone.</p>
    <dl className="numbers">
      <Metric label="Total complaints" value={d.total} hint="Includes linked reports"/>
      <Metric label="Unresolved" value={d.unresolved} hint="Current status is not Verified"/>
      <Metric label="Administrative completion" value={pct(d.completed,d.total)} hint={d.completed+' / '+d.total+' ever reported complete, including later disputes'}/>
      <Metric label="Observed recurrences" value={d.recurrences} hint="Distinct linked returns after a verified repair and damage observation"/>
      {time('Median to acknowledgement',d.timings.ack)}
      {time('Median to completion',d.timings.completion)}
    </dl>
    <h2>Repair attempts</h2>
    <p>Each officer completion starts one attempt. A second repair on a reopened complaint counts separately.</p>
    <dl className="numbers">
      <Metric label="Resident verification" value={pct(d.verified,n)} hint={d.verified+' / '+n+' attempts confirmed'}/>
      <Metric label="Verification gap" value={pct(d.gap,n)} hint={d.gap+' / '+n+' unconfirmed, including disputes'}/>
      <Metric label="Disputed repairs" value={pct(d.disputed,n)} hint={d.disputed+' / '+n+' attempts reopened'}/>
    </dl>
    <h2>Category comparison</h2>
    {d.total?<div className="comparison">
      {Object.entries(d.categories).map(([name,c])=><div key={name}>
        <b>{name}</b><span>{c.total} reports · {c.unresolved} unresolved</span>
        <div className="fraction"><i style={{width:c.verified/c.total*100+'%'}}/></div>
        <span>{c.verified}/{c.total} verified · {pct(c.verified,c.total)}</span>
      </div>)}
    </div>:<p>No complaints to compare.</p>}
  </>
}

function Intervals({data:d}:{data:Result}){
  const rows=d.repairs.filter(r=>r.bounds)
  const n=d.repairs.length
  const max=rows.reduce((m,r)=>Math.max(m,r.bounds![1]),0)
  return <>
    <h2>Repair durability</h2>
    <p>Observation coverage · {d.damage+d.intact}/{n} attempts with an intact check, including confirmation ({pct(d.damage+d.intact,n)}). Follow-up after confirmation · {d.followup}/{n}.</p>
    <dl className="numbers">
      <Metric label="Deterioration observed" value={d.damage} hint="Intact, then damaged"/>
      <Metric label="Intact observations only" value={d.intact} hint="Condition since last check unknown"/>
      <Metric label="Insufficient evidence" value={d.unknown} hint="Includes disputes and incomplete records"/>
    </dl>
    {rows.length>0?<figure className="lifetimes">
      <figcaption>Possible time to deterioration · {rows.length} attempts</figcaption>
      <p>Elapsed from completion. Open circle excludes the last intact check. Filled circle includes the first damage observation. Labels are rounded.</p>
      <div className="bands" tabIndex={0} aria-label="Individual repair intervals">
        <div className="band scale"><span>Report / attempt</span><div>{[0,.5,1].map(x=><span key={x}>{duration(max*x)}</span>)}</div></div>
        {rows.map(r=>{
          const [l,u]=r.bounds!
          return <div className="band" key={r.ref+r.attempt}>
            <div><code>{r.ref} / {r.attempt}</code><time>{date(r.at)}</time></div>
            <div>
              <div className="line" aria-hidden="true"><i style={{left:l/max*100+'%',width:(u-l)/max*100+'%'}}/></div>
              <span>{duration(l)===duration(u)?l+' s < T ≤ '+u+' s':duration(l)+' < T ≤ '+duration(u)}</span>
            </div>
          </div>
        })}
      </div>
    </figure>:<p>No observed intervals with both required checks.</p>}
    <p className="flag">Insufficient evidence for population survival estimates. Checks are voluntary and uneven. Silence provides no evidence of continued service.</p>
    {!!n&&<details><summary>All {n} repair attempts</summary>
      <div className="listing">{d.repairs.map(r=><div key={r.ref+r.attempt}>
        <code>{r.ref} / {r.attempt}</code> · {date(r.at)} · {r.invalid?'Invalid chronology':r.disputed?'Disputed':r.outcome==='unknown'?'Insufficient evidence':r.outcome==='damage'?'Damage observed':'Intact at last check'}
      </div>)}</div>
    </details>}
  </>
}

function Geography({data:d}:{data:Result}){
  const [selected,highlight]=useState(0)
  return <>
    <h2>Reported issue concentrations</h2>
    <p>Coordinate coverage · {d.located}/{d.total} ({pct(d.located,d.total)}). Excluded {d.total-d.located} missing or invalid locations.</p>
    {d.located>0&&<div className="geo">
      <figure><figcaption>Relative position · north up · schematic only</figcaption>
        <div className="fieldplot" role="img" aria-label="Relative group positions. Counts and categories follow.">
          {d.groups.map((g,i)=><span key={i} className={i===selected?'highlight':''} title={'Group '+(i+1)+' · '+g.count+' reports'}
            style={{left:g.x+'%',top:g.y+'%',width:Math.min(46,19+Math.sqrt(g.count)*5)}}>{i+1}</span>)}
        </div>
      </figure>
      <div>
        <p>Select a group to highlight its anchor. Close markers can overlap.</p>
        <div className="listing">{d.groups.map((g,i)=><button key={i} aria-pressed={selected===i}
          onFocus={()=>highlight(i)} onClick={()=>highlight(i)} onMouseEnter={()=>highlight(i)}>
          <strong>Group {i+1} · {g.count} {g.count===1?'report':'reports'}</strong>
          <span>{Object.entries(g.categories).map(([k,n])=>k+' '+n).join(' · ')}</span>
        </button>)}</div>
      </div>
    </div>}
    <p>In reference order, each report joins the first group whose anchor is within {d.rules.radius} m by Haversine distance, or starts a new group. Numbers mark anchors on an offline diagram. Reports remain separate. Concentration may reflect reporting activity.</p>
  </>
}

function Inspection({data:d}:{data:Result}){
  const [limit,more]=useState(8)
  return <>
    <h2>Inspection queue · {d.flags.length}</h2>
    <p>Oldest submissions first. Review suggestions only. These rules cannot predict failure or establish responsibility.</p>
    <p>Flag linked returns, open disputes, chains of at least {d.rules.repeat} returns, unresolved reports aged {d.rules.overdue}+ days and completions awaiting verification for {d.rules.grace}+ days.</p>
    {!d.flags.length&&<p>No reports meet the current rules.</p>}
    {d.flags.slice(0,limit).map(f=><article className="case" key={f.ref}>
      <b>{f.category} · {f.status}</b>
      {d.source==='live'?<a className="jump" href={'#track/'+f.ref}>{f.ref} →</a>:<code>{f.ref}</code>}
      <time>{date(f.created)}</time>
      {f.reasons.map(reason=><p key={reason}>{reason}</p>)}
    </article>)}
    {limit<d.flags.length&&<button className="outlineBtn" onClick={()=>more(limit+12)}>Show more reports</button>}
  </>
}

export default function Analytics({version}:{version:number}){
  const [source,choose]=useState<Result['source']>('live')
  const [rules,apply]=useState('radius=250&overdue=14&grace=3&repeat=2')
  const [data,setData]=useState<Result>()
  const [error,setError]=useState('')
  const [retry,refresh]=useState(0)
  const liveVersion=source==='live'?version:0
  useEffect(()=>{
    let active=true
    const load=()=>api<Result>('analytics?source='+source+'&'+rules)
      .then(d=>{if(active){setData(d);setError('')}})
      .catch(e=>{if(active)setError(e.message)})
    load()
    const timer=source==='live'?window.setInterval(load,60000):0
    return ()=>{active=false;clearInterval(timer)}
  },[source,rules,liveVersion,retry])
  return <section className="intelligence">
    <small>Municipal infrastructure intelligence</small>
    <div className="switcher">
      {(['live','synthetic'] as const).map(s=><button key={s} aria-pressed={s===source} onClick={()=>{
        if(s!==source){setData(undefined);setError('');choose(s)}
      }}>{s==='live'?<><BarChart3/>Operational records</>:<><FlaskConical/>Synthetic demonstration</>}</button>)}
    </div>
    <div className={source==='synthetic'?'flag source':'source'} role="status">
      {source==='synthetic'?'Synthetic data only · Seed 90317 · Separate from operations':'Operational data · All recorded complaints'}
    </div>
    <details><summary><Settings2/> Adjust grouping and inspection rules</summary>
      <form className="rules" onSubmit={e=>{
        e.preventDefault()
        const next=new URLSearchParams(Array.from(new FormData(e.currentTarget),([k,v])=>[k,String(v)])).toString()
        if(next!==rules){setData(undefined);apply(next)}
      }}>
        <label>Radius (m)<input type="number" name="radius" defaultValue={250} min={10} max={2000} required/></label>
        <label>Unresolved days<input type="number" name="overdue" defaultValue={14} min={1} max={365} required/></label>
        <label>Verification wait (days)<input type="number" name="grace" defaultValue={3} min={0} max={90} required/></label>
        <label>Repeat count<input type="number" name="repeat" defaultValue={2} min={2} max={10} required/></label>
        <button>Apply rules</button>
      </form>
      <p>Applies only to this view. No complaint records change.</p>
    </details>
    {error&&<div role="alert">{error} {data&&'Showing last loaded data.'}<button onClick={()=>refresh(retry+1)}>Retry</button></div>}
    {data?<><Overview data={data}/><Intervals data={data}/><Geography key={data.located} data={data}/><Inspection data={data} key={rules+source}/></>:!error&&<p>Loading analytics…</p>}
  </section>
}
