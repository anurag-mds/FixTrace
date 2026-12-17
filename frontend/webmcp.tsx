import {api,categories,type Complaint,type RecordDetail,type User} from './api'
import {useWebMCP,type WebMCPOptions} from 'use-webmcp-tool'

type JsonSchema={type:'object',properties:Record<string,Record<string,unknown>>,required?:string[],additionalProperties?:boolean}
type WebMcpTool=Omit<WebMCPOptions<unknown,unknown>,'enabled'|'pending'>

export type WebMcpPhase='unavailable'|'available'|'registered'|'failed'
export type WebMcpState={phase:WebMcpPhase,tools:string[],error?:string}

const REF_RE=/^FT-[0-9A-F]{20}$/

function isRecord(value:unknown):value is Record<string,unknown>{
  return typeof value==='object'&&value!==null&&!Array.isArray(value)
}

function fail(code:string,message:string){
  return {ok:false,error:{code,message}}
}

function rejectExtra(obj:Record<string,unknown>,allowed:string[]){
  const bad=Object.keys(obj).filter(k=>!allowed.includes(k))
  return bad.length?`Unexpected argument(s): ${bad.join(', ')}.`:''
}

function parseRef(input:unknown){
  if(!isRecord(input))return {error:fail('invalid_arguments','Provide an object containing ref.')}
  const extra=rejectExtra(input,['ref'])
  if(extra)return {error:fail('invalid_arguments',extra)}
  if(typeof input.ref!=='string')return {error:fail('invalid_arguments','ref must be a string.')}
  const ref=input.ref.trim().toUpperCase()
  if(!REF_RE.test(ref))return {error:fail('invalid_arguments','ref must match FT- followed by 20 hexadecimal characters.')}
  return {ref}
}

function assertActive(signal?:AbortSignal){
  if(signal?.aborted)throw new DOMException('Aborted','AbortError')
}

function parseDraftInput(input:unknown){
  if(!isRecord(input))return {error:fail('invalid_arguments','Provide an object with report draft fields.')}
  const allowed=['category','street','landmark','description']
  const extra=rejectExtra(input,allowed)
  if(extra)return {error:fail('invalid_arguments',extra)}
  const category=input.category===undefined?categories[0]:input.category
  if(typeof category!=='string'||!categories.includes(category))
    return {error:fail('invalid_arguments',`category must be one of: ${categories.join(', ')}.`)}
  for(const key of ['street','landmark','description'] as const){
    if(input[key]!==undefined&&typeof input[key]!=='string')
      return {error:fail('invalid_arguments',`${key} must be a string.`)}
  }
  const street=typeof input.street==='string'?input.street.trim():''
  const landmark=typeof input.landmark==='string'?input.landmark.trim():''
  const description=typeof input.description==='string'?input.description.trim():''
  if(street.length>120||landmark.length>120||description.length>800)
    return {error:fail('invalid_arguments','street/landmark max 120 chars; description max 800 chars.')}
  return {draft:{category,street,landmark,description}}
}

function parseRuleNumber(value:unknown,name:string,min:number,max:number,fallback:number){
  if(value===undefined)return {value:fallback}
  if(typeof value!=='number'||!Number.isInteger(value)||value<min||value>max)
    return {error:`${name} must be an integer between ${min} and ${max}.`}
  return {value}
}

export function buildTools(user:User|null):WebMcpTool[]{
  const list:WebMcpTool[]=[
    {
      name:'get_civic_categories',
      description:'Return the supported civic infrastructure complaint categories.',
      inputSchema:{type:'object',properties:{},additionalProperties:false},
      annotations:{readOnlyHint:true,untrustedContentHint:false},
      execute:(input,ctx)=>{
        assertActive(ctx.signal)
        if(input!==undefined&&(!isRecord(input)||Object.keys(input).length>0))
          return fail('invalid_arguments','get_civic_categories accepts no arguments.')
        return {ok:true,categories:[...categories]}
      }
    },
    {
      name:'track_civic_report',
      description:'Read public status and chronological timeline for an FT- complaint reference.',
      inputSchema:{
        type:'object',
        properties:{ref:{type:'string',description:'Complaint tracking reference starting with FT-.'}},
        required:['ref'],
        additionalProperties:false
      },
      annotations:{readOnlyHint:true,untrustedContentHint:true},
      execute:async(input,ctx)=>{
        assertActive(ctx.signal)
        const parsed=parseRef(input)
        if(parsed.error)return parsed.error
        const sig=ctx.signal
        try{
          const record=await api<RecordDetail>('reports/'+parsed.ref,'',undefined,{},8000,sig)
          return {
            ok:true,
            ref:record.ref,
            category:record.category,
            street:record.street,
            landmark:record.landmark,
            description:record.description,
            status:record.status,
            created:record.created,
            previous:record.previous,
            linked:record.linked,
            events:record.events.map(e=>({status:e.status,note:e.note,at:e.at}))
          }
        }catch(e){
          if(e instanceof DOMException&&e.name==='AbortError')throw e
          return fail('request_failed',(e as Error).message)
        }
      }
    },
    {
      name:'explain_repair_durability',
      description:'Return deterministic interval-censored repair lifetime bounds and evidence limitations for an FT- reference.',
      inputSchema:{
        type:'object',
        properties:{ref:{type:'string',description:'Complaint tracking reference starting with FT-.'}},
        required:['ref'],
        additionalProperties:false
      },
      annotations:{readOnlyHint:true,untrustedContentHint:true},
      execute:async(input,ctx)=>{
        assertActive(ctx.signal)
        const parsed=parseRef(input)
        if(parsed.error)return parsed.error
        const sig=ctx.signal
        try{
          const record=await api<RecordDetail>('reports/'+parsed.ref,'',undefined,{},8000,sig)
          const {repair,intact,damage,bounds}=record.lifetime
          let explanation='No measured deterioration interval is available.'
          if(bounds){
            explanation=`Elapsed time T satisfies ${bounds[0]} < T <= ${bounds[1]} seconds (uncertainty width ${bounds[2]} seconds). Exact failure timestamp is unknown.`
          }else if(record.status==='Reopened'){
            explanation='Officer completion was disputed by the resident; no intact repair lifetime exists.'
          }else if(!repair){
            explanation='No officer repair completion has been recorded yet.'
          }else if(!intact){
            explanation='No confirmed intact observation is recorded; lifetime is unknown.'
          }else{
            explanation='No subsequent damage observation is recorded. Absence of damage reports does not prove continued intact condition.'
          }
          return {
            ok:true,
            ref:record.ref,
            status:record.status,
            repairCompletedAt:repair,
            latestIntactAt:intact,
            firstDamagedAt:damage,
            lowerBoundSeconds:bounds?bounds[0]:null,
            upperBoundSeconds:bounds?bounds[1]:null,
            uncertaintyWidthSeconds:bounds?bounds[2]:null,
            explanation,
            limitations:'Bounds depend on voluntary timestamped observations. Exact failure dates and survival probabilities are not inferred.'
          }
        }catch(e){
          if(e instanceof DOMException&&e.name==='AbortError')throw e
          return fail('request_failed',(e as Error).message)
        }
      }
    }
  ]

  if(user?.role==='resident'){
    list.push(
      {
        name:'prepare_civic_report',
        description:'Populate the editable manual complaint draft for an authenticated resident without submitting it.',
        inputSchema:{
          type:'object',
          properties:{
            category:{type:'string',enum:[...categories]},
            street:{type:'string',description:'Street or locality (2-120 characters).'},
            landmark:{type:'string',description:'Nearby landmark (2-120 characters).'},
            description:{type:'string',description:'Issue description (5-800 characters).'}
          },
          additionalProperties:false
        },
        annotations:{readOnlyHint:false,untrustedContentHint:false,consequentialHint:false},
        execute:async(input,ctx)=>{
          assertActive(ctx.signal)
          const parsed=parseDraftInput(input)
          if(parsed.error)return parsed.error
          const sig=ctx.signal
          try{
            const active=await api<User|null>('session','',undefined,{},5000,sig)
            assertActive(ctx.signal)
            if(!active||active.role!=='resident'||active.name!==user.name)
              return fail('unauthorized','Active resident session required.')
            const draft={...parsed.draft,request_id:crypto.randomUUID(),pending:false}
            sessionStorage.setItem('draft:'+active.name,JSON.stringify(draft))
            window.dispatchEvent(new CustomEvent('fixtrace:draft'))
            if(location.hash&&location.hash!=='#report')location.hash='report'
            const missing:string[]=[]
            if(draft.street.length<2)missing.push('street')
            if(draft.landmark.length<2)missing.push('landmark')
            if(draft.description.length<5)missing.push('description')
            return {
              ok:true,
              prepared:true,
              submitted:false,
              confirmationRequired:true,
              missing,
              draft:{category:draft.category,street:draft.street,landmark:draft.landmark,description:draft.description}
            }
          }catch(e){
            if(e instanceof DOMException&&e.name==='AbortError')throw e
            return fail('request_failed',(e as Error).message)
          }
        }
      },
      {
        name:'get_my_complaints',
        description:'Return the authenticated resident account complaint history and status notifications.',
        inputSchema:{type:'object',properties:{},additionalProperties:false},
        annotations:{readOnlyHint:true,untrustedContentHint:true},
        execute:async(input,ctx)=>{
          assertActive(ctx.signal)
          if(input!==undefined&&(!isRecord(input)||Object.keys(input).length>0))
            return fail('invalid_arguments','get_my_complaints accepts no arguments.')
          const sig=ctx.signal
          try{
            const data=await api<{user:User,reports:Complaint[],notifications:unknown[]}>('workspace','',undefined,{},8000,sig)
            assertActive(ctx.signal)
            if(data.user.role!=='resident')return fail('forbidden','Resident session required.')
            return {ok:true,owner:data.user.name,complaints:data.reports,notifications:data.notifications}
          }catch(e){
            if(e instanceof DOMException&&e.name==='AbortError')throw e
            return fail('request_failed',(e as Error).message)
          }
        }
      }
    )
  }

  if(user?.role==='administrator'){
    list.push({
      name:'get_inspection_priorities',
      description:'Return rule-based engineering inspection flags and explanations for the authenticated administrator.',
      inputSchema:{
        type:'object',
        properties:{
          radius:{type:'integer',minimum:10,maximum:2000},
          overdue:{type:'integer',minimum:1,maximum:365},
          grace:{type:'integer',minimum:0,maximum:90},
          repeat:{type:'integer',minimum:2,maximum:10}
        },
        additionalProperties:false
      },
      annotations:{readOnlyHint:true,untrustedContentHint:true},
      execute:async(input,ctx)=>{
        assertActive(ctx.signal)
        const obj=input===undefined?{}:input
        if(!isRecord(obj))return fail('invalid_arguments','Arguments must be an object.')
        const extra=rejectExtra(obj,['radius','overdue','grace','repeat'])
        if(extra)return fail('invalid_arguments',extra)
        const r=parseRuleNumber(obj.radius,'radius',10,2000,250)
        const o=parseRuleNumber(obj.overdue,'overdue',1,365,14)
        const g=parseRuleNumber(obj.grace,'grace',0,90,3)
        const rep=parseRuleNumber(obj.repeat,'repeat',2,10,2)
        for(const item of [r,o,g,rep])if(item.error)return fail('invalid_arguments',item.error)
        const sig=ctx.signal
        try{
          const qs=`source=live&radius=${r.value}&overdue=${o.value}&grace=${g.value}&repeat=${rep.value}`
          const data=await api<{total:number,unresolved:number,recurrences:number,rules:Record<string,number>,flags:unknown[]}>('analytics?'+qs,'',undefined,{},8000,sig)
          assertActive(ctx.signal)
          return {
            ok:true,
            total:data.total,
            unresolved:data.unresolved,
            recurrences:data.recurrences,
            rules:data.rules,
            priorities:data.flags,
            limitations:'Default inspection flags indicate review priority only and do not establish contractor fault or failure probability.'
          }
        }catch(e){
          if(e instanceof DOMException&&e.name==='AbortError')throw e
          return fail('request_failed',(e as Error).message)
        }
      }
    })
  }

  return list
}

function useToolRegistration(name:string,tool:WebMcpTool|undefined,enabled:boolean){
  const inactive:WebMcpTool={
    name:'inactive_'+name,
    description:'Inactive role-specific tool.',
    inputSchema:{type:'object',properties:{},additionalProperties:false},
    execute:()=>null
  }
  return useWebMCP({...tool||inactive,enabled:enabled&&Boolean(tool)})
}

export function useWebMcpTools(ready:boolean,user:User|null):WebMcpState{
  const tools=buildTools(user)
  const byName=new Map(tools.map(tool=>[tool.name,tool]))
  const categories=useToolRegistration('categories',byName.get('get_civic_categories'),ready)
  const track=useToolRegistration('track',byName.get('track_civic_report'),ready)
  const durability=useToolRegistration('durability',byName.get('explain_repair_durability'),ready)
  const prepare=useToolRegistration('prepare',byName.get('prepare_civic_report'),ready)
  const complaints=useToolRegistration('complaints',byName.get('get_my_complaints'),ready)
  const priorities=useToolRegistration('priorities',byName.get('get_inspection_priorities'),ready)
  const states=[
    ['get_civic_categories',categories],
    ['track_civic_report',track],
    ['explain_repair_durability',durability],
    ['prepare_civic_report',prepare],
    ['get_my_complaints',complaints],
    ['get_inspection_priorities',priorities]
  ] as const
  const active=states.filter(([name])=>byName.has(name))
  const error=active.find(([,state])=>state.error)?.[1].error
  const registered=active.filter(([,state])=>state.registered).map(([name])=>name)
  const allRegistered=active.length>0&&active.every(([,state])=>state.registered)
  const supported=active.some(([,state])=>state.supported)
  return {
    phase:error?'failed':allRegistered?'registered':supported?'available':'unavailable',
    tools:registered,
    ...(error?{error:error.message}:{})
  }
}

const labels:Record<WebMcpPhase,string>={
  unavailable:'Browser support unavailable',
  available:'WebMCP available',
  registered:'Tools registered',
  failed:'Registration failed'
}

export function WebMcpStatus({state}:{state:WebMcpState}){
  return <details className="webmcp-status">
    <summary>
      <span>WebMCP: {labels[state.phase]}</span>
      {state.phase==='registered'&&<span> · {state.tools.length} tools</span>}
    </summary>
    <div className="webmcp-body">
      <p>WebMCP exposes FixTrace actions directly to browser-native AI agents via <code>document.modelContext</code> using your current browser session.</p>
      <p><b>Available tools:</b> {state.tools.length?state.tools.join(', '):'None registered in this browser.'}</p>
      {state.error&&<p role="alert">{state.error}</p>}
      <p><b>Human confirmation:</b> <code>prepare_civic_report</code> only fills your editable complaint draft. A resident must review and press Submit report.</p>
      <p><b>Vs Civic Copilot:</b> Civic Copilot runs FixTrace’s local Qwen3 1.7B assistant via Ollama, whereas WebMCP lets external browser agents invoke structured page tools.</p>
    </div>
  </details>
}
