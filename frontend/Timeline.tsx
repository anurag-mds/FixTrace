import {useEffect,useState} from 'react'
import {ClipboardList,ClipboardCheck,HardHat,Wrench,BadgeCheck,MessageSquareWarning,TriangleAlert,Link2,Eye,Clock,MapPin} from 'lucide-react'
import {api,stages,type History} from './api'

const icons:Record<string,typeof Eye>={
  Reported:ClipboardList,Acknowledged:ClipboardCheck,'In Progress':HardHat,'Progress note':ClipboardList,
  'Repair Completed':Wrench,Verified:BadgeCheck,Reopened:MessageSquareWarning,
  'Damage observed':TriangleAlert,'Still intact':Eye,Unchecked:Clock,'Different nearby problem':MapPin
}
function date(value:string|null){
  return value?new Date(value).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'})+' IST':'Unknown'
}
export function Events({events,linked}:{events:History['events'],linked?:string|null}){
  const last=[...events].reverse().find(e=>e.status==='Progress note'||stages.slice(1).includes(e.status))
  return <ol>{events.map((event,i)=>{
    const Icon=icons[event.status]||Eye
    return <li key={i} data-kind={event.status}><Icon aria-hidden="true"/><b>{event.status}</b>
      <time dateTime={event.at}>{date(event.at)}</time>
      <p>{event===last&&<strong>Latest officer update · </strong>}{event.note}</p>
      {linked&&event.status==='Damage observed'&&<a className="jump" href={'#track/'+linked}><Link2/>Recurrence · {linked}</a>}
    </li>
  })}</ol>
}

const labels=['Repair completed','Last observed intact','First observed damaged']
const explanations=[
  'The officer recorded completion. Elapsed time starts here.',
  'This is the latest check that found the repair intact. Earlier gaps were not continuously monitored.',
  'This is the first report of new damage to that repair. Deterioration may have happened earlier.'
]

function WindowPlot({bounds}:{bounds:number[]}){
  const [active,select]=useState(1)
  const [low,high,width]=bounds
  const [scale,unit]=high>=86400?[86400,'days'] as const:high>=3600?[3600,'hours'] as const:
    high>=60?[60,'minutes'] as const:high>=1?[1,'seconds'] as const:[0.001,'milliseconds'] as const
  const format=(n:number)=>Number((n/scale).toPrecision(4))
  const rounded=bounds.some(n=>Math.abs(format(n)*scale-n)>1e-9)
  const same=format(low)===format(high)
  const locations=[0,100*low/high,100]
  return <>
    <h2>{same?'Narrow failure window':<>{format(low)} &lt; T ≤ {format(high)} {unit}</>}</h2>
    <p>Interval width · {format(width)} {unit}{rounded?' · rounded display':''}</p>
    <figure className="plot" aria-label="Possible deterioration window">
      <figcaption>Elapsed {unit} since reported completion</figcaption>
      <div className="axis">
        <div className="uncertain" style={{left:locations[1]+'%'}}/>
        {[0,1,2,3,4].map(i=><span className="tick" key={i} style={{left:(25*i)+'%'}}>{format(high*i/4)}</span>)}
        {labels.map((label,i)=><button type="button" key={label} style={{left:locations[i]+'%'}}
          className={'pin pin'+i} aria-label={label+' · '+format([0,low,high][i])+' '+unit}
          aria-describedby={'hint'+i} onMouseEnter={()=>select(i)} onFocus={()=>select(i)} onClick={()=>select(i)}>{i+1}</button>)}
      </div>
      {labels.map((label,i)=><p key={label} id={'hint'+i} className={active===i?'hint':'sr-only'}>
        <strong>{i+1} · {label}</strong> {explanations[i]}</p>)}
    </figure>
    <p>Damage occurred after the last intact check and by the first damage report. The amber band shows that uncertainty. Only the marked observations are known.</p>
    <p className="sr-only">The possible lifetime is greater than {low} seconds and at most {high} seconds.</p>
    {rounded&&<details><summary>Precise elapsed seconds</summary>{low} &lt; T ≤ {high} seconds</details>}
  </>
}

export function Evidence({history}:{history:History}){
  const {repair,intact,damage,bounds}=history.lifetime
  const disputed=history.events.at(-1)?.status==='Reopened'
  return <article className="evidence">
    <small>Repair lifetime</small>
    {bounds&&<WindowPlot bounds={bounds}/>}
    <dl>{labels.map((label,i)=>
      <div key={label}><dt>{i+1} · {label}</dt><dd>{date([repair||history.events.find(e=>e.status==='Repair Completed')?.at||null,intact,damage][i])}</dd></div>)}</dl>
    {bounds?<p className="flag">Exact failure time unknown. Engineering inspection recommended.</p>:
      <p>Lifetime unknown. {disputed?'The resident disputed completion. No intact repair was confirmed.':intact?'No damage observation recorded. Silence does not establish present condition.':'No confirmed intact observation.'}</p>}
  </article>
}

const presets=[
  ['A','Confirmed repair followed by recurrence','A confirmed repair later showed damage. The two checks bound the possible lifetime T.'],
  ['B','Repair disputed before confirmation','The original problem remains open. Without a confirmed repair, this remains a dispute.'],
  ['C','Repair with insufficient observations','The repair was confirmed once. A later condition check is missing, so its lifetime remains unknown.']
]
export function Example(){
  const [index,select]=useState(0)
  const [history,setHistory]=useState<History>()
  const [error,setError]=useState('')
  useEffect(()=>{
    let current=true
    api<History>('example?preset='+presets[index][0]).then(h=>{if(current)setHistory(h)})
      .catch(e=>{if(current)setError(e.message)})
    return ()=>{current=false}
  },[index])
  return <section className="mx-auto max-w-3xl">
    <small>Synthetic examples · December 2026</small>
    <h1>How long did the repair last?</h1>
    <p>Illustrative observations only. These examples stay outside the complaint queue.</p>
    <div className="presets" role="group" aria-label="Repair scenarios">
      {presets.map(([letter,name],i)=><button key={letter} aria-pressed={i===index} onClick={()=>{
        if(i!==index){setHistory(undefined);setError('');select(i)}
      }}>{letter}. {name}</button>)}
    </div>
    <p role="status">{presets[index][2]}</p>
    {history?<><Evidence key={index} history={history}/><Events events={history.events}/></>:<p>{error||'Loading example…'}</p>}
    <a className="jump" href="#report">Back to reporting</a>
  </section>
}
