export const categories = ['Pothole','Garbage accumulation','Broken streetlight','Water leakage','Drainage problem','Other']
export const stages = ['Reported','Acknowledged','In Progress','Repair Completed']
export const nextAction = ['An officer will review your report.', 'The officer will begin work.', 'The officer will record completion.', 'Officer reported completion. No further action required.']
export type Complaint = {ref:string,category:string,street:string,landmark:string,description:string,status:string,created:string,review?:number,recurring?:number,assigned?:string,latitude?:number,longitude?:number,photo?:number,completion?:number,latest?:string}
export type History = {events:{status:string,note:string,at:string}[],lifetime:{repair:string|null,intact:string|null,damage:string|null,bounds:number[]|null}}
export type RecordDetail = Complaint & History & {previous:string|null,linked:string|null,mine?:boolean}
export type User={name:string,role:'officer'|'resident'|'administrator'}
export class ApiError extends Error{
  constructor(message:string,public status:number){super(message)}
}

export async function api<T>(path:string,key='',data?:object,headers:Record<string,string>={},timeout=8000,signal?:AbortSignal):Promise<T>{
  let response
  const limit=AbortSignal.timeout(timeout)
  const combined=signal?(typeof AbortSignal.any==='function'?AbortSignal.any([limit,signal]):signal):limit
  try {
    response = await fetch('/api/'+path,{
      method:data?'POST':'GET',cache:'no-store',signal:combined,
      headers:{'Content-Type':'application/json',...headers,...(key?{Authorization:'Bearer '+key}:{})},
      body:JSON.stringify(data)
    })
  } catch (err) {
    if(signal?.aborted||(err instanceof DOMException&&err.name==='AbortError'))throw err
    throw new Error('Connection interrupted. Check the local server and retry.')
  }
  if(!response.ok){
    const error = await response.json().catch(()=>({}))
    throw new ApiError(typeof error.detail==='string'? error.detail : 'Check your entries and try again.',response.status)
  }
  return response.json()
}

